from __future__ import annotations

import pytest

from asec.tracing import TraceContext, TraceEventCreate, get_trace_event, list_trace_events, record_trace_event


def test_trace_context_creates_nested_execution_ids():
    graph = TraceContext.new_graph_run(project_id="project-1")
    subgraph = graph.enter_subgraph()
    node = subgraph.enter_node()
    edge = node.enter_edge()
    tool = edge.with_tool_execution("tool-1").with_lock("lock-1")

    assert graph.graph_run_id
    assert subgraph.graph_run_id == graph.graph_run_id
    assert subgraph.subgraph_run_id
    assert node.subgraph_run_id == subgraph.subgraph_run_id
    assert node.node_run_id
    assert edge.edge_run_id
    assert tool.tool_execution_id == "tool-1"
    assert tool.lock_id == "lock-1"
    assert tool.project_id == "project-1"


def test_record_trace_event_persists_context_and_metadata(conn):
    context = (
        TraceContext.new_graph_run(project_id="project-1")
        .enter_subgraph()
        .enter_node()
        .with_worker_team(worker_team_id="team-1", worker_team_task_id="team-task-1")
        .with_worker_run("worker-run-1")
        .with_model_invocation("model-1")
    )

    event_id = record_trace_event(
        conn,
        TraceEventCreate(
            event_type="node.started",
            actor="orchestrator",
            source="worker_team.execute_worker_attempt",
            summary="Worker attempt node started",
            context=context,
            target_type="worker_team_task",
            target_id="team-task-1",
            status="started",
            metadata={"node": "execute_worker_attempt"},
        ),
    )

    event = get_trace_event(conn, event_id)
    assert event["event_type"] == "node.started"
    assert event["graph_run_id"] == context.graph_run_id
    assert event["subgraph_run_id"] == context.subgraph_run_id
    assert event["node_run_id"] == context.node_run_id
    assert event["worker_run_id"] == "worker-run-1"
    assert event["worker_team_id"] == "team-1"
    assert event["worker_team_task_id"] == "team-task-1"
    assert event["model_invocation_id"] == "model-1"
    assert event["metadata"] == {"node": "execute_worker_attempt"}

    assert [row["id"] for row in list_trace_events(conn, graph_run_id=context.graph_run_id)] == [event_id]
    assert [row["id"] for row in list_trace_events(conn, node_run_id=context.node_run_id)] == [event_id]
    assert [row["id"] for row in list_trace_events(conn, model_invocation_id="model-1")] == [event_id]


def test_trace_event_validation_rejects_missing_required_text(conn):
    with pytest.raises(ValueError, match="event_type is required"):
        record_trace_event(
            conn,
            TraceEventCreate(event_type="", actor="orchestrator", source="graph.runner", summary="invalid"),
        )

    with pytest.raises(ValueError, match="metadata must be a dict"):
        record_trace_event(
            conn,
            TraceEventCreate(
                event_type="node.started",
                actor="orchestrator",
                source="graph.runner",
                summary="invalid",
                metadata=[],  # type: ignore[arg-type]
            ),
        )
