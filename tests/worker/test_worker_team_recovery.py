import asyncio

from asec.tools.locks import acquire_lock, list_locks
from asec.worker.models import WorkerRunCreate
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_dispatcher import dispatch_parallel_workers_async
from asec.worker.worker_subloops import (
    complete_worker_subloop,
    create_worker_subloop,
    get_worker_subloop,
    list_worker_attempts,
    record_worker_attempt,
    update_worker_attempt_review,
)
from asec.worker.worker_teams import (
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_tasks,
    list_worker_team_tasks,
    list_worker_teams,
    start_worker_team_task,
)
from asec.worker.dispatch_team_recovery import reconcile_terminal_running_team_tasks
from asec.worker.workers import create_worker_run
from tests.worker.dispatcher_fakes import PromptDecompositionClient, PromptEditingClient
from tests.worker.dispatcher_helpers import copy_worker_prompt, create_ready_dispatch_task


def dispatch_parallel_workers(*args, **kwargs):
    return asyncio.run(dispatch_parallel_workers_async(*args, **kwargs))


def test_dispatch_recovers_running_team_task_with_terminal_subloop(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    stale_team_id = create_worker_team(conn, config, task_id=task_id)
    stale_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=stale_team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Verify stale slice",
                goal="Verify stale slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["slice verified"],
            )
        ],
    )
    stale_subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": stale_team_id, "worker_team_task_id": stale_task_ids[0]},
    )
    start_worker_team_task(conn, config, worker_team_task_id=stale_task_ids[0])
    complete_worker_subloop(conn, config, worker_subloop_id=stale_subloop_id, status="failed")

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

    assert result.task_results[0].error is None
    teams = list_worker_teams(conn, task_id=task_id)
    stale_team = next(team for team in teams if team["id"] == stale_team_id)
    retry_team = next(team for team in teams if team["id"] != stale_team_id)
    assert stale_team["status"] == "failed"
    assert retry_team["status"] == "succeeded"
    stale_task = list_worker_team_tasks(conn, stale_team_id)[0]
    assert stale_task["status"] == "failed"
    assert "Recovered stale running team task" in stale_task["blocker"]


def test_dispatch_recovers_stale_created_subloop_and_releases_path_lock(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Recover created subloop")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Interrupted slice",
                goal="Run slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["done"],
            )
        ],
    )[0]
    subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_id},
    )
    start_worker_team_task(conn, config, worker_team_task_id=team_task_id)
    conn.execute("UPDATE worker_subloops SET started_at = ? WHERE id = ?", ("2000-01-01T00:00:00+00:00", subloop_id))
    conn.execute("UPDATE worker_team_tasks SET started_at = ? WHERE id = ?", ("2000-01-01T00:00:00+00:00", team_task_id))
    assert acquire_lock(conn, "worker:path:pkg", "orchestrator:parallel-dispatch") is True

    assert reconcile_terminal_running_team_tasks(conn, config, worker_team_id=team_id) is True
    recovered = list_worker_team_tasks(conn, team_id)[0]
    assert recovered["status"] == "blocked"
    assert "subloop" in recovered["blocker"]
    assert recovered["metadata"]["stale_recovery_escalation"]["status"] == "blocked"
    assert recovered["metadata"]["stale_recovery_escalation"]["reason_code"] == "operational_blocked"
    assert recovered["metadata"]["stale_recovery_escalation"]["repair_path"]
    assert list_locks(conn) == []


def test_recovery_preserves_retry_requested_orphan_subloop(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Recover retryable orphan")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Retry slice",
                goal="Retry slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["done"],
            )
        ],
    )[0]
    subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_id},
    )
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id), actor="worker")
    attempt_id = record_worker_attempt(conn, config, worker_subloop_id=subloop_id, worker_run_id=run_id)
    update_worker_attempt_review(
        conn,
        config,
        attempt_id=attempt_id,
        status="retry_requested",
        critique="Retry with the corrected command.",
        actor="team_lead",
    )
    start_worker_team_task(conn, config, worker_team_task_id=team_task_id)
    conn.execute("UPDATE worker_subloops SET started_at = ? WHERE id = ?", ("2000-01-01T00:00:00+00:00", subloop_id))
    conn.execute("UPDATE worker_team_tasks SET started_at = ? WHERE id = ?", ("2000-01-01T00:00:00+00:00", team_task_id))

    assert reconcile_terminal_running_team_tasks(conn, config, worker_team_id=team_id) is True

    recovered = list_worker_team_tasks(conn, team_id)[0]
    assert recovered["status"] == "running"
    assert recovered["worker_subloop_id"] == subloop_id
    assert get_worker_subloop(conn, subloop_id)["status"] == "running"
    assert list_worker_attempts(conn, subloop_id)[0]["status"] == "retry_requested"


def test_dispatch_resumes_running_team_task_with_metadata_linked_subloop(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Resume slice",
                goal="Resume interrupted slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["slice resumed"],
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

    assert result.task_results[0].error is None
    assert result.task_results[0].worker_subloop_id == subloop_id
    attempts = list_worker_attempts(conn, subloop_id)
    assert [attempt["status"] for attempt in attempts] == ["retry_requested", "succeeded"]
    team_task = list_worker_team_tasks(conn, team_id)[0]
    assert team_task["worker_subloop_id"] == subloop_id
    assert team_task["status"] == "succeeded"


def test_dispatch_resumes_created_team_task_subloop_with_no_attempts(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Resume unstarted slice",
                goal="Resume a slice whose subloop was created before dispatch stopped.",
                owned_paths=["pkg"],
                acceptance_criteria=["slice resumed from created subloop"],
            )
        ],
    )
    subloop_id = create_worker_subloop(
        conn,
        config,
        task_id=task_id,
        metadata={"worker_team_id": team_id, "worker_team_task_id": team_task_ids[0]},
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

    assert result.task_results[0].error is None
    assert result.task_results[0].worker_subloop_id == subloop_id
    team_task = list_worker_team_tasks(conn, team_id)[0]
    assert team_task["worker_subloop_id"] == subloop_id
    assert team_task["status"] == "succeeded"


def test_dispatch_finalizes_stale_failed_team_and_creates_retry_team(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    stale_team_id = create_worker_team(conn, config, task_id=task_id)
    stale_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=stale_team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Failed slice",
                goal="Do first slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["first slice done"],
            ),
            WorkerTeamTaskSpec(
                title="Dependent slice",
                goal="Do second slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["second slice done"],
                dependencies=["Failed slice"],
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=stale_task_ids[0],
        status="failed",
        blocker="local attempts exhausted",
    )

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

    assert result.task_results[0].error is None
    teams = list_worker_teams(conn, task_id=task_id)
    stale_team = next(team for team in teams if team["id"] == stale_team_id)
    retry_team = next(team for team in teams if team["id"] != stale_team_id)
    assert stale_team["status"] == "failed"
    assert retry_team["status"] == "succeeded"
    assert result.task_results[0].worker_team_id == retry_team["id"]
    assert result.task_results[0].changed_files == ["pkg/module.py"]
