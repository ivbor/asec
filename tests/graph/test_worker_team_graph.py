from __future__ import annotations

import asyncio

from asec.graph import run_graph
from asec.graph.subgraphs.worker_team import build_worker_team_task_graph
from asec.control.tasks import get_task
from asec.tracing import list_trace_events
from asec.worker.worker_subloops import get_worker_subloop
from tests.worker.test_worker_dispatcher import PromptDecompositionClient, PromptEditingClient, RetryThenPassClient
from tests.worker.test_worker_dispatcher import _copy_worker_prompt, _ready_task


def test_worker_team_graph_executes_single_team_task_with_trace(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    worker_client = PromptEditingClient(config.root)

    result = asyncio.run(
        run_graph(
            conn,
            build_worker_team_task_graph(),
            state={
                "config": config,
                "task_id": task_id,
                "worker_client": worker_client,
                "team_lead_client": PromptDecompositionClient(),
                "actor": "orchestrator",
                "isolate_worktree": False,
                "enforce_tool_loop": False,
            },
        )
    )

    dispatch_result = result.state["dispatch_task_result"]
    assert result.visited_nodes == ["prepare_team_task", "execute_worker_subloop", "record_team_result"]
    assert dispatch_result.worker_subloop_status == "succeeded"
    assert dispatch_result.changed_files == ["pkg/module.py"]
    assert get_task(conn, task_id)["status"] == "needs_review"
    assert get_worker_subloop(conn, dispatch_result.worker_subloop_id)["status"] == "succeeded"

    events = list_trace_events(conn, graph_run_id=result.trace_context.graph_run_id)
    assert [event["source"] for event in events if event["event_type"] == "node.started"] == [
        "worker_team_task.prepare_team_task",
        "worker_team_task.execute_worker_subloop",
        "worker_team_task.record_team_result",
    ]
    execute_node_id = next(
        event["node_run_id"]
        for event in events
        if event["event_type"] == "node.started" and event["source"] == "worker_team_task.execute_worker_subloop"
    )
    model_events = [event for event in events if event["event_type"].startswith("model.invocation.")]
    assert [event["event_type"] for event in model_events] == [
        "model.invocation.requested",
        "model.invocation.started",
        "model.invocation.finished",
    ]
    assert {event["node_run_id"] for event in model_events} == {execute_node_id}


def test_worker_team_graph_keeps_retry_inside_subgraph(conn, config):
    _copy_worker_prompt(config)
    task_id = _ready_task(conn, config, "pkg", "Task one")
    worker_client = RetryThenPassClient(config.root)

    result = asyncio.run(
        run_graph(
            conn,
            build_worker_team_task_graph(),
            state={
                "config": config,
                "task_id": task_id,
                "worker_client": worker_client,
                "team_lead_client": PromptDecompositionClient(),
                "actor": "orchestrator",
                "isolate_worktree": False,
                "enforce_tool_loop": False,
            },
        )
    )

    dispatch_result = result.state["dispatch_task_result"]
    assert dispatch_result.worker_subloop_status == "succeeded"
    assert len(dispatch_result.review_ids) == 2
    assert len(worker_client.requests) == 2
    assert "subloop_retry" in worker_client.requests[1].prompt
