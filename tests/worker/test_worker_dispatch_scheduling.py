import asyncio

from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task, get_task
from asec.tools.locks import acquire_lock, list_locks
from asec.worker.dispatch_selection import candidate_tasks
from asec.worker.worker_dispatcher import (
    dispatch_parallel_workers_async,
    get_sprint_worker_run,
    list_sprint_worker_runs,
)
from tests.worker.dispatcher_fakes import PromptDecompositionClient, PromptEditingClient
from tests.worker.dispatcher_helpers import copy_worker_prompt, create_ready_dispatch_task, git, init_git_repo


def dispatch_parallel_workers(*args, **kwargs):
    return asyncio.run(dispatch_parallel_workers_async(*args, **kwargs))


def test_candidate_tasks_include_running_tasks_for_resumable_team_selection(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Running task", "desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Resume worker team",
            goal="Continue a resumable worker team",
            owner_role="worker",
            owned_paths=["pkg"],
            acceptance_criteria=["continued"],
        ),
    )
    transition_task(conn, config, task_id=task_id, new_status="ready", actor="test")
    conn.execute("UPDATE tasks SET status = 'running' WHERE id = ?", (task_id,))

    rows = candidate_tasks(conn, task_ids=None, project_id=project_id, sprint_plan_id=None)

    assert [row["id"] for row in rows] == [task_id]


def test_dispatch_parallel_workers_skips_overlapping_task_scope(conn, config):
    copy_worker_prompt(config)
    task_one = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    task_two = create_ready_dispatch_task(conn, config, "pkg/sub", "Task two")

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

    assert result.selected_task_ids == [task_one]
    assert [(task.task_id, task.reason) for task in result.skipped_tasks] == [
        (task_two, "owned paths overlap with selected task")
    ]
    assert get_task(conn, task_one)["status"] == "needs_review"
    assert get_task(conn, task_two)["status"] == "ready"


def test_dispatch_parallel_workers_skips_locked_paths(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    acquire_lock(conn, "worker:path:pkg", "other-dispatcher")
    conn.commit()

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

    assert result.selected_task_ids == []
    assert result.task_results == []
    assert result.skipped_tasks[0].task_id == task_id
    assert result.skipped_tasks[0].reason == "owned path is locked: pkg"
    assert get_task(conn, task_id)["status"] == "ready"
    sprint_run = get_sprint_worker_run(conn, result.sprint_worker_run_id)
    assert sprint_run["status"] == "completed"
    assert sprint_run["selected_task_ids"] == []
    assert sprint_run["skipped_tasks"][0]["task_id"] == task_id


def test_dispatch_parallel_workers_records_failed_sprint_worker_run(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")

    def failing_factory():
        raise RuntimeError("client unavailable")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=failing_factory,
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )

    assert result.task_results[0].error == "RuntimeError: client unavailable"
    sprint_run = get_sprint_worker_run(conn, result.sprint_worker_run_id)
    assert sprint_run["status"] == "failed"
    assert sprint_run["task_results"][0]["error"] == "RuntimeError: client unavailable"


def test_sprint_worker_run_list_filters_and_validation(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")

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
    sprint_run = get_sprint_worker_run(conn, result.sprint_worker_run_id)

    assert [item["id"] for item in list_sprint_worker_runs(conn, status="completed")] == [
        result.sprint_worker_run_id
    ]
    assert [item["id"] for item in list_sprint_worker_runs(conn, project_id=sprint_run["project_id"])] == [
        result.sprint_worker_run_id
    ]

    try:
        list_sprint_worker_runs(conn, status="unknown")
    except ValueError as exc:
        assert "invalid sprint worker run status" in str(exc)
    else:
        raise AssertionError("expected ValueError")

    try:
        get_sprint_worker_run(conn, "missing")
    except ValueError as exc:
        assert "sprint worker run not found" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_dispatch_parallel_workers_skips_unmerged_dependencies(conn, config):
    copy_worker_prompt(config)
    dependency = create_ready_dispatch_task(conn, config, "dep", "Dependency")
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one", dependencies=[dependency])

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

    assert result.selected_task_ids == []
    assert result.skipped_tasks[0].reason == f"dependency task is not merged: {dependency}"


def test_dispatch_parallel_workers_ignores_lineage_source_task_dependencies(conn, config):
    copy_worker_prompt(config)
    source_task_id = create_ready_dispatch_task(conn, config, "dep", "Source task")
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one", dependencies=[f"source_task:{source_task_id}"])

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

    assert result.selected_task_ids == [task_id]
    assert result.skipped_tasks == []
    assert result.task_results[0].changed_files == ["pkg/module.py"]


def test_dispatch_parallel_workers_can_use_git_worktree_isolation(conn, config):
    copy_worker_prompt(config)
    init_git_repo(config.root)
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    git(config.root, "add", ".")
    git(config.root, "commit", "-m", "baseline")

    result = dispatch_parallel_workers(
        conn,
        config,
        client_factory=lambda: PromptEditingClient(config.root),
        team_lead_client_factory=PromptDecompositionClient,
        task_ids=[task_id],
        max_workers=1,
        isolate_worktrees=True,
        enforce_tool_loop=False,
    )

    assert result.selected_task_ids == [task_id]
    assert result.task_results[0].changed_files == ["pkg/module.py"]
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "VALUE = 'Task one'\n"
    assert list_locks(conn) == []
