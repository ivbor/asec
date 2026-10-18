from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import inspect
from dataclasses import dataclass, field
from typing import Any, Awaitable, Callable

from asec.tracing import TraceContext, TraceEventCreate, record_trace_event


GraphState = dict[str, Any]
NodeCallable = Callable[[DatabaseConnection, TraceContext, GraphState], "NodeResult | Awaitable[NodeResult]"]
EdgeCondition = Callable[["NodeResult", GraphState], bool]


@dataclass(frozen=True)
class NodeResult:
    status: str = "succeeded"
    summary: str = "Node completed"
    output: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "NodeResult":
        if not self.status.strip():
            raise ValueError("node result status is required")
        if not self.summary.strip():
            raise ValueError("node result summary is required")
        if not isinstance(self.output, dict):
            raise ValueError("node result output must be a dict")
        if not isinstance(self.metadata, dict):
            raise ValueError("node result metadata must be a dict")
        return self


@dataclass(frozen=True)
class GraphEdge:
    name: str
    source: str
    target: str
    condition: EdgeCondition | None = None
    stop_statuses: set[str] = field(default_factory=lambda: {"blocked", "failed"})

    def matches(self, result: NodeResult, state: GraphState) -> bool:
        if result.status in self.stop_statuses:
            return False
        if self.condition is None:
            return True
        return self.condition(result, state)


@dataclass(frozen=True)
class GraphDefinition:
    name: str
    start_node: str
    nodes: dict[str, NodeCallable]
    edges: tuple[GraphEdge, ...] = ()

    def validate(self) -> "GraphDefinition":
        if not self.name.strip():
            raise ValueError("graph name is required")
        if self.start_node not in self.nodes:
            raise ValueError(f"graph start node is not registered: {self.start_node}")
        for edge in self.edges:
            if edge.source not in self.nodes:
                raise ValueError(f"graph edge source is not registered: {edge.source}")
            if edge.target not in self.nodes:
                raise ValueError(f"graph edge target is not registered: {edge.target}")
        return self


@dataclass(frozen=True)
class GraphRunResult:
    graph_name: str
    trace_context: TraceContext
    visited_nodes: list[str]
    selected_edges: list[str]
    final_node: str
    final_result: NodeResult
    state: GraphState


async def run_graph(
    conn: DatabaseConnection,
    graph: GraphDefinition,
    *,
    state: GraphState | None = None,
    trace_context: TraceContext | None = None,
    actor: str = "orchestrator",
) -> GraphRunResult:
    graph.validate()
    run_state = state or {}
    graph_context = trace_context or TraceContext.new_graph_run(project_id=run_state.get("project_id"), task_id=run_state.get("task_id"))
    subgraph_context = graph_context.enter_subgraph()
    _record(
        conn,
        "graph.run.started",
        actor=actor,
        source=graph.name,
        summary=f"Graph run started: {graph.name}",
        context=graph_context,
        status="started",
    )
    _record(
        conn,
        "subgraph.entered",
        actor=actor,
        source=graph.name,
        summary=f"Subgraph entered: {graph.name}",
        context=subgraph_context,
        status="started",
    )

    current_node = graph.start_node
    visited_nodes: list[str] = []
    selected_edges: list[str] = []
    final_result = NodeResult()
    try:
        while True:
            node_context = subgraph_context.enter_node()
            visited_nodes.append(current_node)
            _record(
                conn,
                "node.started",
                actor=actor,
                source=_node_source(graph.name, current_node),
                summary=f"Node started: {current_node}",
                context=node_context,
                status="started",
            )
            maybe_result = graph.nodes[current_node](conn, node_context, run_state)
            if inspect.isawaitable(maybe_result):
                maybe_result = await maybe_result
            final_result = maybe_result.validate()
            run_state[current_node] = final_result.output
            _record(
                conn,
                "node.finished",
                actor=actor,
                source=_node_source(graph.name, current_node),
                summary=final_result.summary,
                context=node_context,
                status=final_result.status,
                metadata=final_result.metadata,
            )

            matching_edge = _select_edge(conn, graph, current_node, final_result, run_state, node_context, actor=actor)
            if matching_edge is None:
                _record(
                    conn,
                    "subgraph.exited",
                    actor=actor,
                    source=graph.name,
                    summary=f"Subgraph exited: {graph.name}",
                    context=subgraph_context,
                    status=final_result.status,
                )
                _record(
                    conn,
                    "graph.run.finished",
                    actor=actor,
                    source=graph.name,
                    summary=f"Graph run finished: {graph.name}",
                    context=graph_context,
                    status=final_result.status,
                )
                return GraphRunResult(
                    graph_name=graph.name,
                    trace_context=graph_context,
                    visited_nodes=visited_nodes,
                    selected_edges=selected_edges,
                    final_node=current_node,
                    final_result=final_result,
                    state=run_state,
                )

            selected_edges.append(matching_edge.name)
            _record(
                conn,
                "control.yielded",
                actor=actor,
                source=_node_source(graph.name, current_node),
                summary=f"Control yielded from {current_node}",
                context=node_context,
                target_type="graph_node",
                target_id=matching_edge.target,
                status="yielded",
            )
            current_node = matching_edge.target
            _record(
                conn,
                "control.received",
                actor=actor,
                source=_node_source(graph.name, current_node),
                summary=f"Control received by {current_node}",
                context=subgraph_context,
                target_type="graph_node",
                target_id=current_node,
                status="received",
            )
    except Exception as exc:
        _record(
            conn,
            "node.failed",
            actor=actor,
            source=_node_source(graph.name, current_node),
            summary=f"Node failed: {current_node}",
            context=subgraph_context,
            status="failed",
            metadata={"error": f"{type(exc).__name__}: {exc}"},
        )
        _record(
            conn,
            "graph.run.failed",
            actor=actor,
            source=graph.name,
            summary=f"Graph run failed: {graph.name}",
            context=graph_context,
            status="failed",
            metadata={"failed_node": current_node, "error": f"{type(exc).__name__}: {exc}"},
        )
        raise


def _select_edge(
    conn: DatabaseConnection,
    graph: GraphDefinition,
    source_node: str,
    result: NodeResult,
    state: GraphState,
    context: TraceContext,
    *,
    actor: str,
) -> GraphEdge | None:
    for edge in [edge for edge in graph.edges if edge.source == source_node]:
        edge_context = context.enter_edge()
        selected = edge.matches(result, state)
        _record(
            conn,
            "edge.evaluated",
            actor=actor,
            source=f"{graph.name}.{edge.name}",
            summary=f"Edge evaluated: {edge.name}",
            context=edge_context,
            target_type="graph_node",
            target_id=edge.target,
            status="selected" if selected else "skipped",
            metadata={"source": edge.source, "target": edge.target},
        )
        if selected:
            _record(
                conn,
                "edge.selected",
                actor=actor,
                source=f"{graph.name}.{edge.name}",
                summary=f"Edge selected: {edge.name}",
                context=edge_context,
                target_type="graph_node",
                target_id=edge.target,
                status="selected",
                metadata={"source": edge.source, "target": edge.target},
            )
            return edge
    return None


def _record(
    conn: DatabaseConnection,
    event_type: str,
    *,
    actor: str,
    source: str,
    summary: str,
    context: TraceContext,
    target_type: str | None = None,
    target_id: str | None = None,
    status: str | None = None,
    metadata: dict[str, Any] | None = None,
) -> str:
    event_id = record_trace_event(
        conn,
        TraceEventCreate(
            event_type=event_type,
            actor=actor,
            source=source,
            summary=summary,
            context=context,
            target_type=target_type,
            target_id=target_id,
            status=status,
            metadata=metadata or {},
        ),
    )
    _commit_trace_event(conn)
    return event_id


def _commit_trace_event(conn: DatabaseConnection) -> None:
    try:
        conn.commit()
    except sqlite3.Error:
        conn.rollback()
        raise


def _node_source(graph_name: str, node_name: str) -> str:
    return f"{graph_name}.{node_name}"
