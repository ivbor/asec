import asyncio
import json

from asec.control.models import TaskCreate
from asec.control.tasks import create_task, get_task
from asec.graph.main import get_main_tick_status, run_main_loop_async
from asec.planning.pm import list_interview_turns
from asec.tracing import list_trace_events
from asec.worker.async_dispatch_jobs import (
    AsyncDispatchJobCreate,
    create_async_dispatch_job,
    list_async_dispatch_jobs,
    schedule_queued_async_dispatch_jobs,
)
from asec.worker.models import WorkerRunCreate
from asec.worker.worker_dispatcher import get_sprint_worker_run
from asec.worker.worker_subloops import (
    create_worker_subloop,
    get_worker_subloop,
    record_worker_attempt,
    update_worker_attempt_review,
)
from asec.worker.workers import create_worker_run, get_worker_run, list_worker_reviews
from tests.integration.test_main_tick import (
    DecompositionForModuleUpdateClient,
    IterativeToolClient,
    PromptAwareWorkerClient,
    TeamLeadDecompositionClient,
    UnclearRequirementsBlockerClient,
    _planned_task,
    run_main_tick,
)
from tests.worker.test_worker_execution import _copy_worker_prompt


def test_main_tick_dispatches_ready_workers_only_when_requested(conn, config):
    _copy_worker_prompt(config)
    project_id, task_id = _planned_task(conn, config)
    client = IterativeToolClient()

    result = run_main_tick(
        conn,
        config,
        project_id=project_id,
        dispatch_workers=True,
        client_factory=lambda: client,
        team_lead_client_factory=lambda: DecompositionForModuleUpdateClient(),
        isolate_worktrees=False,
    )

    assert result.dispatch_result is not None
    assert result.dispatch_result.selected_task_ids == [task_id]
    assert result.dispatch_result.task_results[0].changed_files == ["pkg/module.py"]
    assert result.dispatch_result.task_results[0].worker_subloop_status == "succeeded"
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'server'\n"
    run = get_worker_run(conn, result.dispatch_result.task_results[0].worker_run_id)
    assert run["status"] == "reviewed"
    assert len(run["model_invocation_ids"]) == 2


def test_main_tick_uses_team_lead_client_for_dispatch_decomposition(conn, config):
    _copy_worker_prompt(config)
    project_id, task_id = _planned_task(
        conn,
        config,
        acceptance_criteria=["first slice is done", "second slice is done"],
    )
    worker = PromptAwareWorkerClient()
    team_lead = TeamLeadDecompositionClient()

    result = run_main_tick(
        conn,
        config,
        project_id=project_id,
        dispatch_workers=True,
        client_factory=lambda: worker,
        team_lead_client_factory=lambda: team_lead,
        isolate_worktrees=False,
    )

    assert result.dispatch_result is not None
    assert len(team_lead.requests) == 1
    assert result.dispatch_result.task_results[0].worker_team_id is not None
    assert result.dispatch_result.task_results[0].worker_subloop_status == "succeeded"
    payload = json.loads(worker.requests[0].prompt)
    assert payload["task"]["title"] == "First orchestrated slice"
    assert payload["task"]["acceptance_criteria"] == ["first slice is done"]
    assert payload["parent_task"]["acceptance_criteria"] == ["first slice is done", "second slice is done"]
    assert get_task(conn, task_id)["status"] == "ready"


def test_main_tick_can_dispatch_workers_through_async_bridge(conn, config):
    _copy_worker_prompt(config)
    project_id, task_id = _planned_task(conn, config)
    worker = PromptAwareWorkerClient()

    result = run_main_tick(
        conn,
        config,
        project_id=project_id,
        dispatch_workers=True,
        async_worker_dispatch=True,
        enforce_tool_loop=False,
        client_factory=lambda: worker,
        team_lead_client_factory=lambda: DecompositionForModuleUpdateClient(),
        isolate_worktrees=False,
    )

    assert result.dispatch_result is not None
    assert result.dispatch_result.selected_task_ids == [task_id]
    assert result.dispatch_result.task_results[0].worker_subloop_status == "succeeded"
    run = get_sprint_worker_run(conn, result.dispatch_result.sprint_worker_run_id)
    assert run["metadata"]["mode"] == "main_tick_server"
    assert run["metadata"]["execution_mode"] == "async"
    jobs = list_async_dispatch_jobs(conn, project_id=project_id)
    assert len(jobs) == 1
    assert jobs[0]["status"] == "completed"
    assert jobs[0]["sprint_worker_run_id"] == result.dispatch_result.sprint_worker_run_id
    assert jobs[0]["dispatch_options"]["max_workers"] == 1
    status = get_main_tick_status(conn, project_id=project_id)
    assert status.queued_async_dispatch_jobs == 0
    assert status.running_async_dispatch_jobs == 0
    assert status.failed_async_dispatch_jobs == 0


def test_main_tick_async_dispatch_can_run_supervised_tool_loop(conn, config):
    _copy_worker_prompt(config)
    project_id, task_id = _planned_task(conn, config)
    client = IterativeToolClient()

    result = run_main_tick(
        conn,
        config,
        project_id=project_id,
        dispatch_workers=True,
        async_worker_dispatch=True,
        client_factory=lambda: client,
        team_lead_client_factory=lambda: DecompositionForModuleUpdateClient(),
        isolate_worktrees=False,
    )

    assert result.dispatch_result is not None
    task_result = result.dispatch_result.task_results[0]
    assert result.dispatch_result.selected_task_ids == [task_id]
    assert task_result.worker_subloop_status == "succeeded"
    assert task_result.changed_files == ["pkg/module.py"]
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'server'\n"
    run = get_worker_run(conn, task_result.worker_run_id)
    assert len(run["tool_request_ids"]) == 1
    tool_events = [
        event
        for event in list_trace_events(conn, tool_execution_id=run["tool_request_ids"][0])
        if event["event_type"].startswith("tool.execution.")
    ]
    assert [event["metadata"]["execution_mode"] for event in tool_events] == ["async", "async"]


def test_main_loop_async_schedules_background_worker_dispatch(conn, config):
    _copy_worker_prompt(config)
    project_id, task_id = _planned_task(conn, config)
    worker = PromptAwareWorkerClient()

    results = asyncio.run(
        run_main_loop_async(
            conn,
            config,
            project_id=project_id,
            dispatch_workers=True,
            async_worker_dispatch=True,
            background_async_worker_dispatch=True,
            enforce_tool_loop=False,
            client_factory=lambda: worker,
            team_lead_client_factory=lambda: DecompositionForModuleUpdateClient(),
            isolate_worktrees=False,
            max_ticks=1,
            interval_seconds=0.01,
        )
    )

    assert len(results) == 1
    assert results[0].dispatch_result is None
    jobs = list_async_dispatch_jobs(conn, project_id=project_id)
    assert len(jobs) == 1
    assert jobs[0]["status"] == "completed"
    assert jobs[0]["sprint_worker_run_id"] is not None
    assert jobs[0]["dispatch_options"]["max_workers"] == 1
    run = get_sprint_worker_run(conn, jobs[0]["sprint_worker_run_id"])
    assert run["selected_task_ids"] == [task_id]
    assert run["metadata"]["execution_mode"] == "async"


def test_async_dispatch_scheduler_runs_multiple_queued_jobs_concurrently(conn, config):
    _copy_worker_prompt(config)
    project_id, first_task_id = _planned_task(conn, config)
    (config.root / "pkg_two").mkdir()
    (config.root / "pkg_two" / "module.py").write_text("def run_two():\n    return None\n", encoding="utf-8")
    second_task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id,
            title="Update second module",
            goal="Update second module behavior",
            owner_role="platform",
            owned_paths=["pkg_two"],
            acceptance_criteria=["second module is updated"],
        ),
    )
    run_main_tick(conn, config, project_id=project_id)
    first_job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(
            project_id=project_id,
            dispatch_options={
                "task_ids": [first_task_id],
                "max_workers": 1,
                "execute_metadata": {"mode": "background_stress"},
                "enforce_tool_loop": False,
                "isolate_worktrees": False,
            },
        ),
    )
    second_job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(
            project_id=project_id,
            dispatch_options={
                "task_ids": [second_task_id],
                "max_workers": 1,
                "execute_metadata": {"mode": "background_stress"},
                "enforce_tool_loop": False,
                "isolate_worktrees": False,
            },
        ),
    )

    async def run_scheduler():
        result = await schedule_queued_async_dispatch_jobs(
            conn,
            config,
            project_id=project_id,
            client_factory=PromptAwareWorkerClient,
            team_lead_client_factory=DecompositionForModuleUpdateClient,
            actor="scheduler",
            limit=2,
        )
        await asyncio.gather(*result.tasks)
        return result

    result = asyncio.run(run_scheduler())

    assert result.scheduled_job_ids == [first_job_id, second_job_id]
    jobs = list_async_dispatch_jobs(conn, project_id=project_id)
    jobs_by_id = {job["id"]: job for job in jobs}
    assert jobs_by_id[first_job_id]["status"] == "completed"
    assert jobs_by_id[second_job_id]["status"] == "completed"
    assert jobs_by_id[first_job_id]["sprint_worker_run_id"] != jobs_by_id[second_job_id]["sprint_worker_run_id"]
    first_run = get_sprint_worker_run(conn, jobs_by_id[first_job_id]["sprint_worker_run_id"])
    second_run = get_sprint_worker_run(conn, jobs_by_id[second_job_id]["sprint_worker_run_id"])
    assert first_run["selected_task_ids"] == [first_task_id]
    assert second_run["selected_task_ids"] == [second_task_id]
    assert first_run["metadata"]["execution_mode"] == "async"
    assert second_run["metadata"]["execution_mode"] == "async"


def test_worker_dispatch_unclear_requirements_blocker_reaches_pm_on_first_escalation(conn, config):
    _copy_worker_prompt(config)
    project_id, task_id = _planned_task(
        conn,
        config,
        acceptance_criteria=["parser behavior is implemented according to clarified spreadsheet formula requirements"],
    )
    worker = UnclearRequirementsBlockerClient()

    dispatch_result = run_main_tick(
        conn,
        config,
        project_id=project_id,
        dispatch_workers=True,
        client_factory=lambda: worker,
        team_lead_client_factory=lambda: DecompositionForModuleUpdateClient(),
        isolate_worktrees=False,
    )

    assert dispatch_result.dispatch_result is not None
    task_result = dispatch_result.dispatch_result.task_results[0]
    assert task_result.worker_subloop_status == "blocked"
    run = get_worker_run(conn, task_result.worker_run_id)
    assert run["status"] == "reviewed"
    local_review = list_worker_reviews(conn, worker_run_id=task_result.worker_run_id)[0]
    assert local_review["reviewer_role"] == "team_lead"
    assert local_review["verdict"] == "block"
    turns = list_interview_turns(conn, project_id)
    assert len(turns) == 1
    assert turns[0]["source"] == f"engineering_lead:{task_result.worker_run_id}"
    assert "formula preservation" in turns[0]["question"]

    waiting_result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in waiting_result.actions}
    assert actions["pm_interview.receive_client_answer"].status == "blocked"
    assert "worker_subloop.escalate" not in actions
    assert len(list_interview_turns(conn, project_id)) == 1
    assert get_worker_subloop(conn, task_result.worker_subloop_id)["metadata"]["escalation"]["worker_run_id"] == task_result.worker_run_id
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_resumes_interrupted_running_worker_team(conn, config):
    _copy_worker_prompt(config)
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    from asec.worker.team_specs import WorkerTeamTaskSpec
    from asec.worker.worker_teams import create_worker_team, create_worker_team_tasks, start_worker_team_task

    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Resume orchestrated slice",
                goal="Resume interrupted orchestrated slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["module is updated"],
            )
        ],
    )
    subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_ids[0]},
    )
    prior_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    prior_attempt_id = record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=prior_run_id)
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=prior_attempt_id,
        status="retry_requested",
        critique="Provide passing test evidence.",
        actor="team_lead",
    )
    start_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0])

    worker = PromptAwareWorkerClient()
    result = run_main_tick(
        conn,
        config,
        project_id=project_id,
        dispatch_workers=True,
        client_factory=lambda: worker,
        team_lead_client_factory=lambda: TeamLeadDecompositionClient(),
        isolate_worktrees=False,
    )

    assert result.dispatch_result is not None
    assert result.dispatch_result.selected_task_ids == [task_id]
    assert result.dispatch_result.task_results[0].worker_subloop_id == subloop_id
    assert result.dispatch_result.task_results[0].worker_subloop_status == "succeeded"
    assert len(worker.requests) == 1
