import json
import asyncio

from asec.monitoring.artifacts import read_artifact
from asec.monitoring.audit import list_events
from asec.tools.locks import list_locks
from asec.control.tasks import get_task
from asec.tracing import list_trace_events
from asec.worker.worker_dispatcher import (
    dispatch_parallel_workers_async,
    get_sprint_worker_run,
    list_sprint_worker_runs,
)
from asec.worker.worker_subloops import (
    get_worker_subloop,
    list_worker_attempts,
)
from asec.worker.team_specs import (
    WorkerTeamTaskSpec,
)
from asec.worker.worker_teams import (
    create_worker_team,
    create_worker_team_tasks,
    list_worker_team_tasks,
    list_worker_teams,
    start_worker_team_task,
)
from asec.worker.dispatch_team_recovery import reconcile_terminal_running_team_tasks
from asec.worker.workers import get_worker_run
from tests.worker.dispatcher_fakes import (
    AlwaysIncompleteClient,
    DecompositionClient,
    PromptDecompositionClient,
    PromptEditingClient,
    PromptToolRequestClient,
    RetryThenPassClient,
    StructuredBlockerClient,
)
from tests.worker.dispatcher_helpers import copy_worker_prompt, create_ready_dispatch_task


def dispatch_parallel_workers(*args, **kwargs):
    return asyncio.run(dispatch_parallel_workers_async(*args, **kwargs))


def test_recovery_blocks_stale_running_task_without_subloop(conn, config):
    task_id = _ready_task(conn, config, "pkg", "Recover interrupted dispatch")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[WorkerTeamTaskSpec(title="Orphaned slice", goal="Run the slice.", owned_paths=["pkg"], acceptance_criteria=["done"])],
    )[0]
    conn.execute(
        "UPDATE worker_team_tasks SET status = 'running', started_at = ? WHERE id = ?",
        ("2000-01-01T00:00:00+00:00", team_task_id),
    )

    assert reconcile_terminal_running_team_tasks(conn, config, worker_team_id=team_id) is True
    task = list_worker_team_tasks(conn, team_id)[0]
    assert task["status"] == "blocked"
    assert "dispatch was interrupted" in task["blocker"]


def test_dispatch_parallel_workers_runs_non_overlapping_ready_tasks(conn, config):
    _copy_worker_prompt(config)
    task_one = _ready_task(conn, config, "pkg_one", "Task one")
    task_two = _ready_task(conn, config, "pkg_two", "Task two")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_one, task_two],
        max_workers=2,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.selected_task_ids == [task_one, task_two]
    assert result.sprint_worker_run_id is not None
    assert result.skipped_tasks == []
    assert [task_result.task_id for task_result in result.task_results] == [task_one, task_two]
    assert [task_result.changed_files for task_result in result.task_results] == [
        ["pkg_one/module.py"],
        ["pkg_two/module.py"],
    ]
    assert get_task(conn, task_one)["status"] == "needs_review"
    assert get_task(conn, task_two)["status"] == "needs_review"
    assert [get_worker_run(conn, task_result.worker_run_id)["status"] for task_result in result.task_results] == [
        "reviewed",
        "reviewed",
    ]
    assert [task_result.worker_subloop_status for task_result in result.task_results] == [
        "succeeded",
        "succeeded",
    ], [task_result.error for task_result in result.task_results]
    assert all(task_result.worker_subloop_id for task_result in result.task_results)
    event_types = [event["event_type"] for event in list_events(conn, limit=100)]
    assert "worker_dispatch.started" in event_types
    assert "worker_dispatch.completed" in event_types
    assert "sprint_worker_run.started" in event_types
    assert "sprint_worker_run.completed" in event_types
    assert list_locks(conn) == []
    sprint_run = get_sprint_worker_run(conn, result.sprint_worker_run_id)
    assert sprint_run["status"] == "completed"
    assert sprint_run["selected_task_ids"] == [task_one, task_two]
    assert sprint_run["task_results"][0]["task_id"] == task_one
    assert sprint_run["task_results"][1]["task_id"] == task_two
    assert sprint_run["task_results"][0]["worker_subloop_status"] == "succeeded"
    assert sprint_run["max_workers"] == 2
    assert [item["id"] for item in list_sprint_worker_runs(conn, project_id=sprint_run["project_id"])] == [
        result.sprint_worker_run_id
    ]


def test_dispatch_parallel_workers_uses_enforced_tool_loop_by_default(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=PromptToolRequestClient,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
    )

    assert result.selected_task_ids == [task_id]
    assert result.task_results[0].changed_files == ["pkg/module.py"]
    assert result.task_results[0].failures == []
    run = get_worker_run(conn, result.task_results[0].worker_run_id)
    assert len(run["tool_request_ids"]) == 1
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "VALUE = 'Task one'\n"


def test_dispatch_parallel_workers_runs_child_retry_subloop(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    client = RetryThenPassClient(config.root)

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: client,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.selected_task_ids == [task_id]
    assert result.task_results[0].worker_subloop_status == "succeeded"
    assert result.task_results[0].worker_subloop_id is not None
    assert len(result.task_results[0].review_ids) == 2
    assert len(client.requests) == 2
    assert "subloop_retry" in client.requests[1].prompt
    assert get_worker_subloop(conn, result.task_results[0].worker_subloop_id)["status"] == "succeeded"
    node_sources = [
        event["source"]
        for event in list_trace_events(conn, event_type="node.started")
        if event["source"].startswith("worker_team_task.")
    ]
    assert node_sources == [
        "worker_team_task.prepare_team_task",
        "worker_team_task.execute_worker_subloop",
        "worker_team_task.record_team_result",
    ]
    sprint_run = get_sprint_worker_run(conn, result.sprint_worker_run_id)
    assert sprint_run["task_results"][0]["worker_subloop_status"] == "succeeded"
    assert sprint_run["task_results"][0]["review_ids"] == result.task_results[0].review_ids


def test_dispatch_parallel_workers_runs_one_worker_team_slice_per_tick(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(
        conn,
        config,
        "pkg",
        "Task one",
        acceptance_criteria=["first slice is done", "second slice is done"],
    )
    client = PromptEditingClient(config.root)

    first = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: client,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert first.task_results[0].worker_team_id is not None
    assert first.task_results[0].worker_team_task_id is not None
    assert first.task_results[0].worker_subloop_status == "succeeded"
    assert get_task(conn, task_id)["status"] == "ready"
    teams = list_worker_teams(conn, task_id=task_id)
    assert len(teams) == 1
    assert teams[0]["status"] == "running"
    team_tasks = list_worker_team_tasks(conn, teams[0]["id"])
    assert [item["status"] for item in team_tasks] == ["succeeded", "pending"]
    first_payload = json.loads(client.requests[0].prompt)
    assert first_payload["task"]["acceptance_criteria"] == ["first slice is done"]
    assert first_payload["parent_task"]["acceptance_criteria"] == ["first slice is done", "second slice is done"]

    second = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: client,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert second.task_results[0].worker_team_id == teams[0]["id"]
    assert get_task(conn, task_id)["status"] == "needs_review"
    completed_team = list_worker_teams(conn, task_id=task_id)[0]
    assert completed_team["status"] == "succeeded"
    assert completed_team["metadata"]["final_result_status"] == "succeeded"
    assert completed_team["metadata"]["final_result_ref"]
    assert [item["status"] for item in list_worker_team_tasks(conn, teams[0]["id"])] == ["succeeded", "succeeded"]
    second_payload = json.loads(client.requests[1].prompt)
    assert second_payload["task"]["acceptance_criteria"] == ["second slice is done"]


def test_dispatch_parallel_workers_consolidates_blocked_team_task_before_escalation(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Refactor package", acceptance_criteria=["blocked slice"])
    team_lead = DecompositionClient(
        {
            "internal_tasks": [
                {
                    "title": "Blocked slice",
                    "goal": "Attempt work that discovers a scoped blocker.",
                    "owned_paths": ["pkg"],
                    "acceptance_criteria": ["blocked slice"],
                    "assigned_role": "cli_refactor_worker",
                }
            ]
        }
    )

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=StructuredBlockerClient,
        team_lead_client_factory=lambda: team_lead,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    team = list_worker_teams(conn, task_id=task_id)[0]
    team_task = list_worker_team_tasks(conn, team["id"])[0]
    subloop = get_worker_subloop(conn, result.task_results[0].worker_subloop_id)
    consolidation = team["metadata"]["blocker_consolidation"]
    artifact_row = conn.execute(
        "SELECT content_ref FROM artifacts WHERE id = ?",
        (consolidation["artifact_id"],),
    ).fetchone()
    payload = json.loads(read_artifact(config, artifact_row["content_ref"]))

    assert result.task_results[0].worker_subloop_status == "blocked"
    assert team["status"] == "blocked"
    assert team_task["status"] == "blocked"
    assert "missing owned path" in team_task["blocker"]
    assert consolidation["status"] == "blocked"
    assert consolidation["blocked_internal_task_ids"] == [team_task["id"]]
    assert team["metadata"]["terminal_escalation"]["status"] == "blocked"
    assert team["metadata"]["terminal_escalation"]["evidence"]["blocked_internal_task_ids"] == [team_task["id"]]
    assert team["metadata"]["terminal_escalation"]["repair_path"]
    assert payload["blocked_internal_tasks"][0]["id"] == team_task["id"]
    assert payload["blocked_internal_tasks"][0]["result_ref"] == team_task["result_ref"]
    assert subloop["metadata"]["escalation"]["recommended_next_action"] == "worker_team_blocker_consolidation"
    assert subloop["metadata"]["escalation"]["worker_team_blocker_consolidation_ref"] == consolidation["artifact_id"]


def test_dispatch_parallel_workers_persists_failed_child_retry_subloop(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    client = AlwaysIncompleteClient(config.root)

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: client,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    subloop_id = result.task_results[0].worker_subloop_id
    assert subloop_id is not None
    assert result.task_results[0].worker_subloop_status == "failed"
    assert get_worker_subloop(conn, subloop_id)["status"] == "failed"
    assert [attempt["status"] for attempt in list_worker_attempts(conn, subloop_id)] == [
        "retry_requested",
        "retry_requested",
        "retry_requested",
    ]


def test_dispatch_does_not_mark_running_team_succeeded_when_no_internal_task_is_ready(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="First slice",
                goal="Do first slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["first slice done"],
            ),
            WorkerTeamTaskSpec(
                title="Second slice",
                goal="Do second slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["second slice done"],
                dependencies=["First slice"],
            ),
        ],
    )
    start_worker_team_task(conn, config, worker_team_task_id=team_task_ids[0])

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error == "ValueError: worker team has a running internal task but no ready pending task"
    team = list_worker_teams(conn, task_id=task_id)[0]
    assert team["id"] == team_id
    assert team["status"] == "running"
    team_tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in team_tasks] == ["running", "pending"]


def _ready_task(
    conn,
    config,
    owned_path: str,
    title: str,
    dependencies: list[str] | None = None,
    acceptance_criteria: list[str] | None = None,
) -> str:
    return create_ready_dispatch_task(
        conn,
        config,
        owned_path,
        title,
        dependencies=dependencies,
        acceptance_criteria=acceptance_criteria,
    )


def _copy_worker_prompt(config):
    copy_worker_prompt(config)
