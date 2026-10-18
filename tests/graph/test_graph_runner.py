from __future__ import annotations

import asyncio

import pytest

from asec.graph import GraphDefinition, GraphEdge, NodeResult, run_graph
from asec.tracing import list_trace_events


def test_run_graph_executes_nodes_and_records_trace_events(conn):
    def first(_conn, _context, state):
        state["counter"] = 1
        return NodeResult(summary="First node complete", output={"counter": state["counter"]})

    def second(_conn, _context, state):
        state["counter"] += 1
        return NodeResult(summary="Second node complete", output={"counter": state["counter"]})

    graph = GraphDefinition(
        name="test_graph",
        start_node="first",
        nodes={"first": first, "second": second},
        edges=(GraphEdge(name="first_to_second", source="first", target="second"),),
    )

    result = asyncio.run(run_graph(conn, graph, state={"project_id": "project-1"}, actor="tester"))

    assert result.visited_nodes == ["first", "second"]
    assert result.selected_edges == ["first_to_second"]
    assert result.final_node == "second"
    assert result.final_result.output == {"counter": 2}
    assert result.state["counter"] == 2

    events = list_trace_events(conn, graph_run_id=result.trace_context.graph_run_id)
    assert [event["event_type"] for event in events] == [
        "graph.run.started",
        "subgraph.entered",
        "node.started",
        "node.finished",
        "edge.evaluated",
        "edge.selected",
        "control.yielded",
        "control.received",
        "node.started",
        "node.finished",
        "subgraph.exited",
        "graph.run.finished",
    ]
    assert events[0]["project_id"] == "project-1"
    assert events[2]["source"] == "test_graph.first"
    assert events[8]["source"] == "test_graph.second"


def test_run_graph_commits_trace_events_before_awaiting_async_node(conn):
    observed = {}

    async def start(inner_conn, _context, _state):
        observed["in_transaction"] = inner_conn.in_transaction
        await asyncio.sleep(0)
        return NodeResult(summary="Async node complete")

    graph = GraphDefinition(name="async_graph", start_node="start", nodes={"start": start})

    asyncio.run(run_graph(conn, graph))

    assert observed == {"in_transaction": False}


def test_run_graph_uses_first_matching_edge(conn):
    def start(_conn, _context, _state):
        return NodeResult(status="needs_retry", summary="Start node complete")

    def retry(_conn, _context, _state):
        return NodeResult(summary="Retry node complete")

    def done(_conn, _context, _state):
        return NodeResult(summary="Done node complete")

    graph = GraphDefinition(
        name="conditional_graph",
        start_node="start",
        nodes={"start": start, "retry": retry, "done": done},
        edges=(
            GraphEdge(
                name="start_to_retry",
                source="start",
                target="retry",
                condition=lambda result, _state: result.status == "needs_retry",
            ),
            GraphEdge(name="start_to_done", source="start", target="done"),
        ),
    )

    result = asyncio.run(run_graph(conn, graph))

    assert result.visited_nodes == ["start", "retry"]
    assert result.selected_edges == ["start_to_retry"]


def test_run_graph_stops_after_blocked_node(conn):
    def start(_conn, _context, _state):
        return NodeResult(status="blocked", summary="Waiting for operator")

    def next_node(_conn, _context, _state):
        return NodeResult(summary="Should not run")

    graph = GraphDefinition(
        name="blocked_graph",
        start_node="start",
        nodes={"start": start, "next": next_node},
        edges=(GraphEdge(name="start_to_next", source="start", target="next"),),
    )

    result = asyncio.run(run_graph(conn, graph))

    assert result.visited_nodes == ["start"]
    assert result.selected_edges == []
    assert result.final_result.status == "blocked"


def test_run_graph_records_failed_node_and_reraises(conn):
    def explode(_conn, _context, _state):
        raise RuntimeError("boom")

    graph = GraphDefinition(name="failing_graph", start_node="explode", nodes={"explode": explode})

    with pytest.raises(RuntimeError, match="boom"):
        asyncio.run(run_graph(conn, graph))

    events = list_trace_events(conn, event_type="graph.run.failed")
    assert len(events) == 1
    assert events[0]["metadata"]["failed_node"] == "explode"
    assert "RuntimeError: boom" in events[0]["metadata"]["error"]


def test_graph_definition_validation_rejects_unknown_edge_target(conn):
    graph = GraphDefinition(
        name="invalid_graph",
        start_node="start",
        nodes={"start": lambda _conn, _context, _state: NodeResult()},
        edges=(GraphEdge(name="missing", source="start", target="missing"),),
    )

    with pytest.raises(ValueError, match="graph edge target is not registered"):
        asyncio.run(run_graph(conn, graph))
