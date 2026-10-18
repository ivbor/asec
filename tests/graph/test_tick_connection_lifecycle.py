from types import SimpleNamespace
import asyncio

from asec.graph.main import status as status_module
from asec.graph.main import tick as tick_module


class CommitTrackingConnection:
    def __init__(self):
        self.commits = 0
        self.rollbacks = 0

    def commit(self):
        self.commits += 1

    def rollback(self):
        self.rollbacks += 1


def test_main_loop_commits_each_tick(monkeypatch):
    connection = CommitTrackingConnection()
    async def fake_run_main_tick_async(conn, config, **kwargs):
        return SimpleNamespace(status="succeeded")

    monkeypatch.setattr(
        tick_module,
        "run_main_tick_async",
        fake_run_main_tick_async,
    )

    results = asyncio.run(
        tick_module.run_main_loop_async(
            connection,
            config=object(),
            interval_seconds=0.001,
            max_ticks=2,
        )
    )

    assert len(results) == 2
    assert connection.commits == 2
    assert connection.rollbacks == 0


def test_main_tick_status_exposes_async_dispatch_lifecycle(monkeypatch):
    task_counts = {
        ("planned", False): 1,
        ("planned", True): 2,
        ("ready", False): 3,
    }
    async_counts = {
        "queued": 4,
        "running": 5,
        "completed": 6,
        "failed": 7,
    }

    monkeypatch.setattr(
        status_module,
        "count_codebase_maps_needing_scan",
        lambda conn, *, project_id: 0,
    )
    monkeypatch.setattr(
        status_module,
        "count_tasks_for_main_tick",
        lambda conn, *, project_id, status, context_missing=False: task_counts[(status, context_missing)],
    )
    monkeypatch.setattr(
        status_module,
        "count_worker_runs_by_status",
        lambda conn, *, project_id, status: {"submitted_for_review": 8, "accepted": 9}[status],
    )
    monkeypatch.setattr(
        status_module,
        "count_code_audit_triggers",
        lambda conn, *, project_id, status: 10,
    )
    monkeypatch.setattr(
        status_module,
        "count_async_dispatch_jobs",
        lambda conn, *, project_id, status: async_counts[status],
    )

    status = status_module.get_main_tick_status(object(), project_id="project-1").to_dict()

    assert status["project_id"] == "project-1"
    assert status["code_maps_needing_scan"] == 0
    assert status["planned_tasks"] == 1
    assert status["planned_tasks_without_context"] == 2
    assert status["ready_tasks"] == 3
    assert status["queued_async_dispatch_jobs"] == 4
    assert status["running_async_dispatch_jobs"] == 5
    assert status["completed_async_dispatch_jobs"] == 6
    assert status["failed_async_dispatch_jobs"] == 7
    assert status["worker_results_needing_review"] == 8
    assert status["accepted_worker_runs"] == 9
    assert status["pending_code_audit_triggers"] == 10
    assert "product_validation" in status
