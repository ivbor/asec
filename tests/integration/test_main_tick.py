import asyncio
import json
from pathlib import Path

from asec.planning.architecture_versions import create_architecture_package_revision
from asec.planning.pm import list_interview_turns
from asec.control.capability_reports import create_capability_check_report
from asec.monitoring.artifacts import read_artifact, write_artifact
from asec.monitoring.audit import list_events
from asec.review.code_audits import list_code_audit_triggers
from asec.policies import product_mvp_scenarios, scenario_task
from tests.review.test_code_audits import _accepted_worker_run, _project_with_scanned_map
from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.review.engineering_lead import ensure_worker_blocker_follow_up_relation
from asec.control.models import CapabilityCheckReportCreate, ProjectCreate, TaskCreate
from asec.planning.models import ArchitecturePackageRevisionCreate, SprintTaskCandidateCreate
from asec.worker.models import WorkerResultCreate, WorkerReviewCreate, WorkerRunCreate
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.graph.main import get_main_tick_status, run_main_loop_async, run_main_tick
from asec.control.projects import create_project
from asec.review.quality_benchmarks import regression_coverage_command_text
from asec.monitoring.runtime_logs import list_runtime_logs
from asec.planning.sprint_plans import approve_sprint_plan, create_sprint_plan
from asec.planning.sprint_tasks import list_sprint_task_candidates
from asec.planning.sprint_tasks import create_sprint_task_candidate, promote_sprint_task_candidates
from asec.control.states import transition_task
from asec.control.tasks import create_task, get_task
from asec.tracing import list_trace_events
from asec.worker.worker_subloops import (
    complete_worker_subloop,
    create_worker_subloop,
    get_worker_subloop,
    list_worker_attempts,
    record_worker_attempt,
    update_worker_attempt_review,
)
from asec.worker.workers import (
    create_follow_up_task_candidate_from_worker_blocker,
    create_worker_review,
    create_worker_run,
    get_worker_run,
    list_worker_reviews,
    submit_worker_result,
)
from asec.worker.worker_dispatcher import get_sprint_worker_run
from asec.worker.async_dispatch_jobs import AsyncDispatchJobCreate, create_async_dispatch_job, list_async_dispatch_jobs, schedule_queued_async_dispatch_jobs
from tests.planning.test_architecture_versions import make_approved_package
from tests.planning.test_sprint_plans import sprint_plan_create


class IterativeToolClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        if len(self.requests) == 1:
            return ModelResponse(
                content=json.dumps(
                    {
                        "tool_execution_requests": [
                            {
                                "tool_name": "write_file",
                                "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'server'\n"},
                                "working_directory": ".",
                            }
                        ],
                        "worker_result": {
                            "tests_run": [regression_coverage_command_text()],
                            "test_status": "passed",
                            "failures": [],
                            "acceptance_criteria_coverage": ["module is updated"],
                            "notes": "requested write",
                        },
                    }
                ),
                exit_code=0,
                model="fake-worker",
            )
        return ModelResponse(
            content=json.dumps(
                {
                    "tool_execution_requests": [],
                    "worker_result": {
                        "tests_run": [regression_coverage_command_text()],
                        "test_status": "passed",
                        "failures": [],
                        "acceptance_criteria_coverage": ["module is updated"],
                        "notes": "done",
                    },
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class PromptAwareWorkerClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        return ModelResponse(
            content=json.dumps(
                {
                    "tool_execution_requests": [],
                    "worker_result": {
                        "tests_run": [regression_coverage_command_text()],
                        "test_status": "passed",
                        "failures": [],
                        "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                        "notes": "done",
                    },
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class UnclearRequirementsBlockerClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(
            content=json.dumps(
                {
                    "tool_execution_requests": [],
                    "worker_result": {
                        "tests_run": [],
                        "test_status": "blocked",
                        "failures": [],
                        "acceptance_criteria_coverage": [],
                        "notes": "Blocked because product requirements are ambiguous.",
                        "blocker_report": {
                            "blocker_type": "unclear_requirements",
                            "blocked_on": "Whether spreadsheet formulas must be preserved or only computed values are required.",
                            "evidence": [
                                "task asks for parser behavior but acceptance criteria do not define formula handling"
                            ],
                            "why_worker_cannot_continue": (
                                "The implementation and regression tests differ depending on the product decision."
                            ),
                            "recommended_repair": "Ask PM/client to clarify formula preservation requirements.",
                        },
                    },
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class TeamLeadDecompositionClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(
            content=json.dumps(
                {
                    "internal_tasks": [
                        {
                            "title": "First orchestrated slice",
                            "goal": "Implement only the first orchestrated slice.",
                            "owned_paths": ["pkg"],
                            "acceptance_criteria": ["first slice is done"],
                            "test_expectations": ["pytest tests/integration/test_main_tick.py"],
                            "assigned_role": "platform",
                        },
                        {
                            "title": "Second orchestrated slice",
                            "goal": "Implement only the second orchestrated slice.",
                            "owned_paths": ["pkg"],
                            "acceptance_criteria": ["second slice is done"],
                            "assigned_role": "platform",
                        },
                    ]
                }
            ),
            exit_code=0,
            model="fake-team-lead",
        )


class DecompositionForModuleUpdateClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        parent = payload["parent_task"]
        return ModelResponse(
            content=json.dumps(
                {
                    "internal_tasks": [
                        {
                            "title": parent["title"],
                            "goal": parent["goal"],
                            "owned_paths": parent["owned_paths"],
                            "acceptance_criteria": parent["acceptance_criteria"],
                            "test_expectations": parent["test_expectations"],
                            "assigned_role": parent["owner_role"],
                        }
                    ]
                }
            ),
            exit_code=0,
            model="fake-team-lead",
        )


def test_main_tick_scans_context_and_moves_planned_task_to_ready(conn, config):
    project_id, task_id = _planned_task(conn, config)

    result = run_main_tick(conn, config, project_id=project_id)

    assert [action.action_type for action in result.actions] == [
        "code_map.scan",
        "task_context.assemble",
        "task.ready",
    ]
    task = get_task(conn, task_id)
    assert task["status"] == "ready"
    assert task["context_bundle_id"] is not None
    status = get_main_tick_status(conn, project_id=project_id)
    assert status.ready_tasks == 1
    assert status.planned_tasks == 0
    assert status.queued_async_dispatch_jobs == 0
    assert status.running_async_dispatch_jobs == 0
    assert status.failed_async_dispatch_jobs == 0
    logs = list_runtime_logs(conn, project_id=project_id)
    assert [log["action_type"] for log in logs] == [
        "code_map.scan",
        "task_context.assemble",
        "task.ready",
        "main_tick.completed",
    ]
    assert "main_tick.completed" in [event["event_type"] for event in list_events(conn)]
    trace_events = list_trace_events(conn, project_id=project_id)
    assert "graph.run.started" in [event["event_type"] for event in trace_events]
    assert [event["source"] for event in trace_events if event["event_type"] == "node.started"] == [
        "main_tick.pm_interview",
        "main_tick.planning_subgraphs",
        "main_tick.scan_code_maps",
        "main_tick.assemble_task_contexts",
        "main_tick.promote_ready_tasks",
        "main_tick.review_worker_results",
        "main_tick.finalize_subloops",
        "main_tick.escalate_subloops",
        "main_tick.gate_code_audits",
    ]


def test_main_tick_stops_at_missing_capability_gate(conn, config):
    project_id, task_id = _planned_task(conn, config, required_capabilities=["missing_tool"])

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["task_context.assemble"].status == "done"
    assert actions["task.ready"].status == "skipped"
    assert "missing_tool" in actions["task.ready"].summary
    task = get_task(conn, task_id)
    assert task["status"] == "planned"
    assert task["context_bundle_id"] is not None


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


def test_main_tick_gates_pending_code_audit_trigger_with_next_action(conn, config):
    project_id = _project_with_scanned_map(conn, config)
    _accepted_worker_run(conn, config, project_id, "pkg/first.py")
    _accepted_worker_run(conn, config, project_id, "pkg/second.py")
    _accepted_worker_run(conn, config, project_id, "pkg/third.py")
    trigger = list_code_audit_triggers(conn, project_id=project_id, status="pending")[0]

    result = run_main_tick(conn, config, project_id=project_id)

    actions = [action for action in result.actions if action.action_type == "code_audit.report.gate"]
    assert len(actions) == 1
    assert actions[0].target_type == "code_audit_trigger"
    assert actions[0].target_id == trigger["id"]
    assert actions[0].status == "blocked"
    assert actions[0].metadata["project_id"] == project_id
    assert actions[0].metadata["report_creation_mode"] == "operator_gated"
    assert "create a code-audit report" in actions[0].metadata["next_action"]
    assert actions[0].metadata["triggering_worker_run_id"] == trigger["triggering_worker_run_id"]


def test_main_tick_creates_engineering_lead_review_for_submitted_worker_result(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    scenario = product_mvp_scenarios()[0]
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(task_id=task_id, metadata=scenario_task(scenario)["metadata"]),
        actor="worker",
    )
    submit_worker_result(
        conn,
        config,
            WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            tests_run=[
                ".venv/bin/python -m pytest --cov=asec --cov-report=term-missing:skip-covered -q"
            ],
            test_status="passed",
            acceptance_criteria_coverage=["module is updated"],
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_review.create"].status == "done"
    assert actions["worker_review.create"].target_id == run_id
    policy_outcome = actions["worker_review.create"].metadata["policy_outcome"]
    assert policy_outcome["kind"] == "accept"
    assert policy_outcome["owner"] == "worker_team"
    assert policy_outcome["retryable"] is False
    assert policy_outcome["product_acceptance"]["status"] == "completed"
    run = get_worker_run(conn, run_id)
    assert run["status"] == "reviewed"
    reviews = list_worker_reviews(conn, worker_run_id=run_id)
    assert reviews[0]["verdict"] == "approve"
    assert reviews[0]["policy_outcome"] == actions["worker_review.create"].metadata["policy_outcome"]
    assert reviews[0]["tests_reviewed"] == [
        ".venv/bin/python -m pytest --cov=asec --cov-report=term-missing:skip-covered -q"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_requests_changes_for_product_false_success_worker_result(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    scenario = product_mvp_scenarios()[3]
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(task_id=task_id, metadata=scenario_task(scenario)["metadata"]),
        actor="worker",
    )
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=[],
            tests_run=["pytest tests/integration/test_main_tick.py"],
            test_status="passed",
            acceptance_criteria_coverage=["claimed feature completed"],
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_review.create"].status == "done"
    policy_outcome = actions["worker_review.create"].metadata["policy_outcome"]
    assert policy_outcome["product_acceptance"]["status"] == "false_success"
    reviews = list_worker_reviews(conn, worker_run_id=run_id)
    assert reviews[0]["verdict"] == "request_changes"
    assert reviews[0]["policy_outcome"]["product_acceptance"]["status"] == "false_success"
    assert any("without recorded code changes" in change for change in reviews[0]["required_changes"])


def test_main_tick_escalates_terminal_worker_subloop_once(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            tests_run=["pytest tests/integration/test_main_tick.py"],
            test_status="passed",
            acceptance_criteria_coverage=["module is already updated"],
        ),
        actor="worker",
    )
    create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="approve",
            findings=["ready for operator"],
            tests_reviewed=["pytest tests/integration/test_main_tick.py"],
        ),
    )
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)
    attempt_id = record_worker_attempt(
        conn,
        config,
        worker_subloop_id=subloop_id,
        worker_run_id=run_id,
        status="submitted",
    )
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=attempt_id,
        status="succeeded",
        review_id=list_worker_reviews(conn, worker_run_id=run_id)[0]["review_id"],
    )
    complete_worker_subloop(conn, config, worker_subloop_id=subloop_id, status="succeeded")

    result = run_main_tick(conn, config, project_id=project_id)

    actions = [action for action in result.actions if action.action_type == "worker_subloop.escalate"]
    assert len(actions) == 1
    assert actions[0].status == "done"
    assert actions[0].metadata["worker_run_id"] == run_id
    assert actions[0].metadata["recommended_operator_decision"] == "accept"
    assert get_worker_subloop(conn, subloop_id)["metadata"]["escalation"]["worker_run_id"] == run_id

    repeated = run_main_tick(conn, config, project_id=project_id)

    assert [action for action in repeated.actions if action.action_type == "worker_subloop.escalate"] == []


def test_main_tick_finalizes_exhausted_running_worker_subloop(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    subloop_id = create_worker_subloop(conn, config, task_id=task_id, max_attempts=3)
    review_ids: list[str] = []
    for _ in range(3):
        run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
        submit_worker_result(
            conn,
            config,
            WorkerResultCreate(
                worker_run_id=run_id,
                changed_files=["pkg/module.py"],
                tests_run=[],
                test_status="not_run",
                acceptance_criteria_coverage=["module changed"],
            ),
            actor="worker",
        )
        review_ids.append(
            create_worker_review(
                conn,
                config,
                WorkerReviewCreate(
                    worker_run_id=run_id,
                    verdict="request_changes",
                    findings=["missing regression evidence"],
                    required_changes=["run regression coverage"],
                ),
            )
        )
        attempt_id = record_worker_attempt(
            conn,
            config,
            worker_subloop_id=subloop_id,
            worker_run_id=run_id,
            status="submitted",
        )
        update_worker_attempt_review(
            conn,
            config,
            attempt_id=attempt_id,
            status="retry_requested",
            review_id=review_ids[-1],
            critique="run regression coverage",
        )
        if get_task(conn, task_id)["status"] == "needs_review":
            transition_task(conn, config, task_id=task_id, new_status="changes_requested")
        if get_task(conn, task_id)["status"] == "changes_requested":
            transition_task(conn, config, task_id=task_id, new_status="ready")
    assert get_worker_subloop(conn, subloop_id)["status"] == "running"

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_subloop.finalize_exhausted"].target_id == subloop_id
    assert actions["worker_subloop.escalate"].target_id == subloop_id
    assert get_worker_subloop(conn, subloop_id)["status"] == "failed"
    assert len(list_worker_attempts(conn, subloop_id)) == 3


def test_main_tick_requests_changes_for_code_without_regression_coverage(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            tests_run=["pytest tests/integration/test_main_tick.py"],
            test_status="passed",
            acceptance_criteria_coverage=["module is updated"],
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_review.create"].status == "done"
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "request_changes"
    assert review["required_changes"] == [
        "Run repo regression coverage benchmark for changed code: "
        ".venv/bin/python -m pytest --cov=asec --cov-report=term-missing:skip-covered -q "
        "with coverage at or above 88%"
    ]


def test_main_tick_approves_verified_no_change_worker_result(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            tests_run=["pytest tests/integration/test_main_tick.py"],
            test_status="passed",
            acceptance_criteria_coverage=["module is already updated"],
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_review.create"].status == "done"
    reviews = list_worker_reviews(conn, worker_run_id=run_id)
    assert reviews[0]["verdict"] == "approve"


def test_main_tick_creates_follow_up_candidate_for_structured_worker_blocker(conn, config):
    project_id, task_id, run_id, plan_id = _approved_sprint_blocker_worker_run(conn, config)

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["worker_blocker.follow_up_candidate.create"].status == "done"
    assert actions["worker_blocker.follow_up_candidate.create"].metadata["action_label"] == "follow_up_candidate_required"
    assert actions["worker_blocker.follow_up_candidate.create"].target_id == run_id
    assert actions["worker_review.triage"].status == "done"
    assert actions["worker_review.triage"].metadata["action_label"] == "follow_up_candidate_required"
    assert actions["worker_review.triage"].target_id == run_id
    draft_candidates = [
        candidate for candidate in list_sprint_task_candidates(conn, sprint_plan_id=plan_id) if candidate["status"] == "draft"
    ]
    assert len(draft_candidates) == 1
    assert draft_candidates[0]["title"] == "Add missing owned path for worker repair"
    run = get_worker_run(conn, run_id)
    assert run["status"] == "reviewed"
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "block"
    assert review["required_changes"] == [
        "Promote or revise the scoped follow-up task before retrying this worker result"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_routes_unclear_requirements_blocker_to_pm_clarification(conn, config):
    project_id, task_id, run_id, plan_id = _approved_sprint_blocker_worker_run(conn, config)
    conn.execute("DELETE FROM worker_blocker_follow_up_task_candidates WHERE worker_run_id = ?", (run_id,))
    conn.execute("DELETE FROM sprint_task_candidates WHERE sprint_plan_id = ?", (plan_id,))
    worker_run = get_worker_run(conn, run_id)
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (worker_run["result_ref"],)).fetchone()
    result_payload = json.loads(read_artifact(config, artifact["content_ref"]))
    result_payload["blocker_report"] = {
        "blocker_type": "unclear_requirements",
        "blocked_on": "Whether the parser must preserve spreadsheet formulas or only final values.",
        "evidence": ["task acceptance criteria says parse spreadsheets but does not define formula behavior"],
        "why_worker_cannot_continue": "The implementation and regression tests differ depending on this product decision.",
        "recommended_repair": "Ask PM/client to clarify formula preservation requirements.",
    }
    updated_ref = write_artifact(
        conn,
        config,
        "worker_result",
        result_payload,
        created_by="worker",
        project_id=project_id,
        task_id=task_id,
    )
    conn.execute("UPDATE worker_runs SET result_ref = ? WHERE id = ?", (updated_ref, run_id))

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["pm_interview.clarification.create"].status == "done"
    assert actions["pm_interview.clarification.create"].target_id == run_id
    assert actions["worker_review.triage"].status == "done"
    assert "worker_blocker.follow_up_candidate.create" not in actions
    turns = list_interview_turns(conn, project_id)
    assert len(turns) == 1
    assert turns[0]["source"] == f"engineering_lead:{run_id}"
    assert "formula preservation" in turns[0]["question"]
    assert list_sprint_task_candidates(conn, sprint_plan_id=plan_id) == []
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "block"
    assert review["required_changes"] == [
        "Wait for the PM clarification answer, update requirements if needed, then retry with clarified scope"
    ]


def test_main_tick_blocks_worker_retry_when_follow_up_already_exists(conn, config):
    project_id, task_id, run_id, plan_id = _approved_sprint_blocker_worker_run(conn, config)
    create_follow_up_task_candidate_from_worker_blocker(
        conn,
        config,
        worker_run_id=run_id,
        sprint_plan_id=plan_id,
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions[run_id].status == "done"
    assert get_worker_run(conn, run_id)["status"] == "reviewed"
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "block"
    assert review["required_changes"] == [
        "Complete the linked blocker follow-up before retrying this worker result"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_links_manual_superseding_candidate_as_worker_blocker(conn, config):
    project_id, task_id, run_id, plan_id = _approved_sprint_blocker_worker_run(conn, config)
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            title="Add line-range read support for worker tool context",
            goal="Allow workers to read focused source slices without overloading context.",
            owner_role="platform",
            owned_paths=["asec/tools/executor.py", "asec/tools/schemas.py", "tests/test_tool_executor.py"],
            acceptance_criteria=["read_file supports bounded line ranges"],
            test_expectations=["pytest tests/test_tool_executor.py"],
            dependencies=[f"source_worker_run:{run_id}"],
            risk_notes=["manual promotion from worker blocker"],
        ),
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions[run_id].status == "done"
    link = conn.execute(
        """
        SELECT *
        FROM worker_blocker_follow_up_task_candidates
        WHERE worker_run_id = ? AND sprint_task_candidate_id = ?
        """,
        (run_id, candidate_id),
    ).fetchone()
    assert link["blocker_key"] == "relevancy_superseding_follow_up"


def test_main_tick_does_not_recheck_completed_blocker_as_top_level_retry_edge(conn, config):
    project_id, task_id, run_id, plan_id = _approved_sprint_blocker_worker_run(conn, config)
    create_worker_review(
        conn,
        config,
        WorkerReviewCreate(
            worker_run_id=run_id,
            verdict="block",
            findings=["worker is blocked by missing tool context"],
            required_changes=["complete linked blocker follow-up"],
        ),
    )
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            title="Add line-range read support for worker tool context",
            goal="Allow workers to read focused source slices without overloading context.",
            owner_role="platform",
            owned_paths=["asec/tools/executor.py", "tests/test_tool_executor.py"],
            acceptance_criteria=["read_file supports bounded line ranges"],
            test_expectations=["pytest tests/test_tool_executor.py"],
            dependencies=[f"source_worker_run:{run_id}"],
        ),
    )
    follow_up_task_id = promote_sprint_task_candidates(conn, config, plan_id)[-1]
    conn.execute("UPDATE tasks SET status = 'merged' WHERE id = ?", (follow_up_task_id,))
    ensure_worker_blocker_follow_up_relation(
        conn,
        config,
        worker_run_id=run_id,
        sprint_task_candidate_id=candidate_id,
    )

    result = run_main_tick(conn, config, project_id=project_id)

    assert [action for action in result.actions if action.action_type == "worker_blocker.recheck"] == []
    assert [action for action in result.actions if action.action_type == "worker_blocker.retry.ready"] == []
    assert get_worker_run(conn, run_id)["status"] == "reviewed"
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_creates_triage_review_for_transport_failure(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    transport_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=transport_run_id,
            test_status="failed",
            failures=["worker model exited with code 1"],
            failure_records=[
                {
                    "error_class": "model_transport_failure",
                    "source": "model_client",
                    "retryable": False,
                }
            ],
            notes="Codex CLI failed before returning usable output.",
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions.get(transport_run_id) is not None
    assert actions[transport_run_id].status == "done"
    assert actions[transport_run_id].metadata["policy_outcome"] == {
        "kind": "failed",
        "owner": "worker_team",
        "retryable": False,
        "reason": "model transport/init failure produced no implementation or blocker evidence",
    }
    assert get_worker_run(conn, transport_run_id)["status"] == "reviewed"
    transport_review = list_worker_reviews(conn, worker_run_id=transport_run_id)[0]
    assert transport_review["verdict"] == "block"
    assert transport_review["required_changes"] == [
        "Retry the task after resolving the worker transport or initialization failure"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_creates_triage_review_for_pre_structured_ownership_blocker(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    ownership_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=ownership_run_id,
            test_status="blocked",
            failures=["Blocked by ownership constraint before structured blockers existed"],
            failure_records=[
                {
                    "error_class": "ownership_violation",
                    "source": "tool_execution",
                    "retryable": True,
                    "operator_action": "request_structured_blocker_or_follow_up",
                }
            ],
            notes="Needs owned path expansion.",
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions[ownership_run_id].status == "done"
    assert get_worker_run(conn, ownership_run_id)["status"] == "reviewed"
    ownership_review = list_worker_reviews(conn, worker_run_id=ownership_run_id)[0]
    assert ownership_review["verdict"] == "request_changes"
    assert ownership_review["required_changes"] == [
        "Submit a structured blocker report or create a scoped follow-up task before retrying"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_creates_request_changes_review_for_tool_contract_error(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=[
                "tool_contract_error: tool request 1 invalid or failed: "
                "ValueError: test_command.command must be a non-empty list"
            ],
            failure_records=[
                {
                    "error_class": "tool_contract_error",
                    "source": "tool_execution",
                    "retryable": True,
                    "operator_action": "request_tool_contract_correction",
                }
            ],
            notes="Worker returned an invalid tool schema.",
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions[run_id].status == "done"
    assert actions[run_id].metadata["action_label"] == "tool_contract_correction_required"
    assert actions[run_id].metadata["policy_outcome"] == {
        "kind": "request_changes",
        "owner": "worker_team",
        "retryable": True,
        "reason": "worker used invalid supervised tool request schemas",
    }
    assert get_worker_run(conn, run_id)["status"] == "reviewed"
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "request_changes"
    assert review["required_changes"] == [
        "Retry with valid supervised tool schemas: edit_file requires path, old, and new; "
        "test_command requires command as a non-empty argv list"
    ]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_main_tick_blocks_tool_policy_failure_for_engineering_lead_remediation(conn, config):
    project_id, task_id = _planned_task(conn, config)
    run_main_tick(conn, config, project_id=project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=[
                "tool_policy_blocker: tool request abc denied by tool policy: "
                "test_command is not in the configured allowlist"
            ],
            failure_records=[
                {
                    "error_class": "permission_denied",
                    "source": "tool_execution",
                    "retryable": True,
                    "operator_action": "request_tool_policy_remediation",
                }
            ],
            notes="Worker reached validation but the command is not allowed.",
        ),
        actor="worker",
    )

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.target_id: action for action in result.actions if action.action_type == "worker_review.triage"}
    assert actions[run_id].status == "done"
    assert actions[run_id].metadata["policy_outcome"] == {
        "kind": "needs_capability",
        "owner": "engineering_lead",
        "retryable": True,
        "reason": "worker is blocked by supervised tool policy or allowlist configuration",
    }
    assert get_worker_run(conn, run_id)["status"] == "reviewed"
    review = list_worker_reviews(conn, worker_run_id=run_id)[0]
    assert review["verdict"] == "block"
    assert review["required_changes"] == [
        "Engineering lead must either add the required command to the tool allowlist "
        "or replan the task to use an already allowed validation command"
    ]
    assert "tool-policy configuration" in review["architecture_alignment"]


def _planned_task(
    conn,
    config,
    *,
    required_capabilities: list[str] | None = None,
    acceptance_criteria: list[str] | None = None,
) -> tuple[str, str]:
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Server Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update module",
            goal="Update module behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=acceptance_criteria or ["module is updated"],
            required_capabilities=required_capabilities or [],
        ),
    )
    return project_id, task_id


def _approved_sprint_blocker_worker_run(conn, config) -> tuple[str, str, str, str]:
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            title="Update worker module",
            goal="Change worker module behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["worker module is updated"],
            test_expectations=["pytest tests/integration/test_main_tick.py"],
        ),
    )
    create_capability_check_report(conn, config, CapabilityCheckReportCreate(sprint_plan_id=plan_id))
    approve_sprint_plan(conn, config, plan_id)
    task_id = promote_sprint_task_candidates(conn, config, plan_id)[0]
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=["missing owned path"],
            blocker_report={
                "blocker_type": "missing_owned_path",
                "blocked_on": "asec/new_module.py",
                "evidence": ["tool request would be out of scope"],
                "why_worker_cannot_continue": "The current task owns only pkg.",
                "recommended_repair": "Create a scoped follow-up task.",
                "suggested_task_candidate": {
                    "title": "Add missing owned path for worker repair",
                    "goal": "Allow the repair module to be created safely.",
                    "owner_role": "platform",
                    "owned_paths": ["asec/new_module.py"],
                    "acceptance_criteria": ["repair module path is represented in task scope"],
                    "test_expectations": ["pytest tests/integration/test_main_tick.py"],
                    "dependencies": [f"source_task:{task_id}"],
                    "required_capabilities": ["filesystem_write"],
                    "risk_notes": ["scope expansion requires review"],
                },
            },
        ),
    )
    return project_id, task_id, run_id, plan_id


def _copy_worker_prompt(config):
    source_prompt = Path(__file__).resolve().parents[2] / "prompts" / "general_software_engineer.md"
    (config.prompts_dir / "general_software_engineer.md").write_text(
        source_prompt.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
