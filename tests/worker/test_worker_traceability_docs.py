from __future__ import annotations

import inspect
from pathlib import Path

from asec.worker import (
    dispatch_execution,
    dispatch_results,
    dispatch_team_results,
    dispatch_team_tasks,
    subloop_execution,
    subloop_reviews,
    worker_dispatcher,
)


def test_worker_readme_documents_execution_path() -> None:
    readme = Path("asec/worker/README.md").read_text(encoding="utf-8")

    expected_steps = [
        "Dispatch starts in `worker_dispatcher.dispatch_parallel_workers`",
        "Dispatch execution enters `dispatch_execution.execute_selected_tasks`",
        "Team decomposition and team-task creation happen in `dispatch_team_tasks.py`",
        "Team task selection enters the worker-team subgraph",
        "Worker attempts run in `subloop_execution.run_worker_subloop_until_terminal`",
        "Local review happens inside the worker-team subloop",
        "Result aggregation returns control upward",
    ]
    for step in expected_steps:
        assert step in readme

    expected_handoffs = [
        "dispatch_selection.candidate_tasks",
        "dispatch_locks.py",
        "team_decomposition.py",
        "worker_execution.execute_worker_task",
        "tool_loop.py",
        "subloop_retry.py",
        "dispatch_results.dispatch_result_from_subloop_result",
    ]
    for handoff in expected_handoffs:
        assert handoff in readme


def test_worker_coordinator_modules_have_traceability_docstrings() -> None:
    modules = [
        worker_dispatcher,
        dispatch_execution,
        dispatch_team_tasks,
        subloop_execution,
        subloop_reviews,
        dispatch_team_results,
        dispatch_results,
    ]

    for module in modules:
        doc = inspect.getdoc(module)
        assert doc is not None
        assert len(doc.split()) >= 12
