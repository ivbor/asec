from __future__ import annotations

import sqlite3
from typing import Any

from asec.control.projects import list_projects
from asec.graph import GraphRunResult, GraphState, NodeResult, run_graph
from asec.graph.main.results import MainTickActionResult
from asec.graph.subgraphs.architecture_council import build_architecture_council_graph
from asec.graph.subgraphs.sprint_planning import build_sprint_planning_graph
from asec.planning.architecture import list_architecture_packages
from asec.planning.architecture_reentry import decide_architecture_reentry
from asec.planning.architecture_versions import list_architecture_package_revisions
from asec.planning.requirements import check_completeness
from asec.planning.sprint_plans import list_sprint_plans
from asec.tracing import TraceContext

from .common import append_actions, node_result, state_actor, state_config, state_project_id


def planning_subgraphs_node(conn: sqlite3.Connection, context: TraceContext, state: GraphState) -> NodeResult:
    actions: list[MainTickActionResult] = []
    for project_id in _target_project_ids(conn, state_project_id(state)):
        if _requirements_approved(conn, project_id):
            actions.extend(_run_ready_project_subgraphs(conn, context, state, project_id))
    append_actions(state, actions)
    return node_result("planning_subgraphs", actions)


def _target_project_ids(conn: sqlite3.Connection, project_id: str | None) -> list[str]:
    if project_id is not None:
        return [project_id]
    return [row["id"] for row in list_projects(conn)]


def _requirements_approved(conn: sqlite3.Connection, project_id: str) -> bool:
    return check_completeness(conn, project_id)["approval_status"] == "approved"


def _run_ready_project_subgraphs(
    conn: sqlite3.Connection,
    context: TraceContext,
    state: GraphState,
    project_id: str,
) -> list[MainTickActionResult]:
    architecture_packages = list_architecture_packages(conn, project_id)
    approved_packages = [package for package in architecture_packages if package["status"] == "approved"]
    if _has_architecture_revision(conn, project_id) and not _has_sprint_plan(conn, project_id):
        return [
            _run_subgraph_action(
                conn,
                context,
                state,
                project_id,
                action_type="sprint_planning.run",
                graph_builder=build_sprint_planning_graph,
                summary="Sprint planning subgraph reached the approved-architecture handoff.",
            )
        ]
    architecture_decision = decide_architecture_reentry(
        conn,
        state_config(state),
        project_id,
        review_client=_client_from_state(state, "engineering_lead_client_factory"),
    )
    if architecture_decision.should_run:
        return [
            _run_subgraph_action(
                conn,
                context,
                state,
                project_id,
                action_type="architecture_council.run",
                graph_builder=build_architecture_council_graph,
                summary="Architecture council subgraph reached the approved-requirements handoff.",
                extra_state={
                    "architecture_reentry_decision": architecture_decision.to_metadata(),
                    "allow_architecture_reentry_revision": architecture_decision.reason == "model_requested_revision",
                },
            )
        ]
    if not approved_packages and not _has_architecture_revision(conn, project_id):
        return [
            MainTickActionResult(
                action_type="architecture_council.skipped",
                target_type="project",
                target_id=project_id,
                status="skipped",
                summary="Architecture council re-entry gate did not require another architecture run.",
                metadata=architecture_decision.to_metadata(),
            )
        ]

    return []


def _has_architecture_revision(conn: sqlite3.Connection, project_id: str) -> bool:
    return bool(list_architecture_package_revisions(conn, project_id=project_id))


def _has_sprint_plan(conn: sqlite3.Connection, project_id: str) -> bool:
    return bool(list_sprint_plans(conn, project_id=project_id))


def _run_subgraph_action(
    conn: sqlite3.Connection,
    context: TraceContext,
    state: GraphState,
    project_id: str,
    *,
    action_type: str,
    graph_builder: Any,
    summary: str,
    extra_state: dict[str, Any] | None = None,
) -> MainTickActionResult:
    graph_result = run_graph(
        conn,
        graph_builder(),
        state=_subgraph_state(state, project_id, extra_state=extra_state),
        trace_context=context,
        actor=state_actor(state),
    )
    return MainTickActionResult(
        action_type=action_type,
        target_type="project",
        target_id=project_id,
        status=_action_status(graph_result),
        summary=summary,
        metadata=_subgraph_metadata(graph_result),
    )


def _action_status(graph_result: GraphRunResult) -> str:
    if graph_result.final_result.status in {"failed", "blocked"}:
        return graph_result.final_result.status
    return "done"


def _subgraph_metadata(graph_result: GraphRunResult) -> dict[str, Any]:
    return {
        "graph_name": graph_result.graph_name,
        "visited_nodes": graph_result.visited_nodes,
        "selected_edges": graph_result.selected_edges,
        "final_node": graph_result.final_node,
        "final_status": graph_result.final_result.status,
        "implementation_state": _implementation_state(graph_result),
    }


def _implementation_state(graph_result: GraphRunResult) -> str:
    proposal = graph_result.state.get("software_architect_proposal")
    if isinstance(proposal, dict) and proposal.get("package_id"):
        return "model_backed_persistence"
    sprint = graph_result.state.get("engineering_lead_generates_candidate_tasks")
    if isinstance(sprint, dict) and sprint.get("sprint_plan_id"):
        return "model_backed_persistence"
    return "skeleton_handoff"


def _subgraph_state(state: GraphState, project_id: str, *, extra_state: dict[str, Any] | None = None) -> dict[str, Any]:
    subgraph_state: dict[str, Any] = {"config": state_config(state), "project_id": project_id, "actor": state_actor(state)}
    for key in ["architecture_client_factory", "engineering_lead_client_factory", "sprint_planner_client_factory"]:
        if key in state:
            subgraph_state[key] = state[key]
    if extra_state:
        subgraph_state.update(extra_state)
    return subgraph_state


def _client_from_state(state: GraphState, key: str) -> Any:
    factory = state.get(key)
    if factory is None:
        return None
    if not callable(factory):
        raise ValueError(f"state['{key}'] must be callable when provided")
    return factory()
