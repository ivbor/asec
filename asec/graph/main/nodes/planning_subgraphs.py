from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
from typing import Any

from asec.control.projects import list_projects
from asec.control.models import WorkflowGateCreate
from asec.control.workflow_gates import ensure_workflow_gate
from asec.graph import GraphRunResult, GraphState, NodeResult, run_graph
from asec.graph.main.action_helpers import blocked_action
from asec.graph.main.results import MainTickActionResult
from asec.graph.subgraphs.architecture_council import build_architecture_council_graph
from asec.graph.subgraphs.sprint_planning import build_sprint_planning_graph
from asec.planning.architecture import list_architecture_packages
from asec.planning.architecture_reviews import list_architecture_reviews
from asec.planning.architecture_reentry import decide_architecture_reentry
from asec.planning.architecture_versions import list_architecture_package_revisions
from asec.planning.requirements import check_completeness
from asec.planning.sprint_plans import list_sprint_plans
from asec.tracing import TraceContext

from .common import append_actions, node_result, state_actor, state_config, state_project_id


async def planning_subgraphs_node(conn: DatabaseConnection, context: TraceContext, state: GraphState) -> NodeResult:
    actions: list[MainTickActionResult] = []
    for project_id in _target_project_ids(conn, state_project_id(state)):
        if _requirements_approved(conn, project_id):
            actions.extend(await _run_ready_project_subgraphs(conn, context, state, project_id))
    append_actions(state, actions)
    return node_result("planning_subgraphs", actions)


def _target_project_ids(conn: DatabaseConnection, project_id: str | None) -> list[str]:
    if project_id is not None:
        return [project_id]
    return [row["id"] for row in list_projects(conn)]


def _requirements_approved(conn: DatabaseConnection, project_id: str) -> bool:
    return check_completeness(conn, project_id)["approval_status"] == "approved"


async def _run_ready_project_subgraphs(
    conn: DatabaseConnection,
    context: TraceContext,
    state: GraphState,
    project_id: str,
) -> list[MainTickActionResult]:
    architecture_packages = list_architecture_packages(conn, project_id)
    approved_packages = [package for package in architecture_packages if package["status"] == "approved"]
    if _has_architecture_revision(conn, project_id) and not _has_sprint_plan(conn, project_id):
        return [
            await _run_subgraph_action(
                conn,
                context,
                state,
                project_id,
                action_type="sprint_planning.run",
                graph_builder=build_sprint_planning_graph,
                summary="Sprint planning subgraph reached the approved-architecture handoff.",
            )
        ]
    architecture_decision = await decide_architecture_reentry(
        conn,
        state_config(state),
        project_id,
        review_client=_client_from_state(state, "engineering_lead_client_factory"),
    )
    if architecture_decision.should_run:
        return [
            await _run_subgraph_action(
                conn,
                context,
                state,
                project_id,
                action_type="architecture_council.run",
                graph_builder=build_architecture_council_graph,
                summary="Architecture council subgraph reached the approved-requirements handoff.",
                extra_state={
                    "architecture_reentry_decision": architecture_decision.to_metadata(),
                    "allow_architecture_reentry_revision": architecture_decision.reason
                    in {"model_requested_revision", "operator_requested_revision"},
                },
            )
        ]
    if not approved_packages and not _has_architecture_revision(conn, project_id):
        review_metadata = _latest_architecture_review_metadata(conn, architecture_decision.package_id)
        recommendation = _architecture_review_recommendation(review_metadata)
        if architecture_decision.package_id:
            ensure_workflow_gate(
                conn,
                state_config(state),
                WorkflowGateCreate(
                    project_id=project_id,
                    gate_type="architecture_review",
                    source="main_tick.planning_subgraphs",
                    source_id=architecture_decision.package_id,
                    target_type="architecture_package",
                    target_id=architecture_decision.package_id,
                    owner="operator",
                    reason="Architecture package requires operator review before sprint planning can proceed.",
                    allowed_actions=["approve_package", "request_architecture_revision"],
                    recommended_action=recommendation["recommended_action"],
                    metadata={**architecture_decision.to_metadata(), **review_metadata, **recommendation},
                ),
                actor=state_actor(state),
            )
        return [
            blocked_action(
                action_type="architecture_council.review_required",
                target_type="project",
                target_id=project_id,
                summary="Architecture package requires operator review before sprint planning can proceed.",
                metadata={
                    **architecture_decision.to_metadata(),
                    "available_actions": ["approve_package", "request_architecture_revision"],
                    **review_metadata,
                    **recommendation,
                },
            )
        ]

    return []


def _has_architecture_revision(conn: DatabaseConnection, project_id: str) -> bool:
    return bool(list_architecture_package_revisions(conn, project_id=project_id))


def _has_sprint_plan(conn: DatabaseConnection, project_id: str) -> bool:
    return bool(list_sprint_plans(conn, project_id=project_id))


def _latest_architecture_review_metadata(conn: DatabaseConnection, package_id: str | None) -> dict[str, Any]:
    if package_id is None:
        return {"review_verdict": None, "review_findings": [], "review_required_changes": [], "review_risks": []}
    reviews = list_architecture_reviews(conn, package_id)
    if not reviews:
        return {"review_verdict": None, "review_findings": [], "review_required_changes": [], "review_risks": []}
    review = reviews[-1]
    return {
        "review_verdict": review["verdict"],
        "review_findings": _json_list(review["findings"]),
        "review_required_changes": _json_list(review["required_changes"]),
        "review_risks": _json_list(review["risks"]),
    }


def _json_list(value: Any) -> list[Any]:
    if isinstance(value, list):
        return value
    if not isinstance(value, str) or not value.strip():
        return []
    try:
        parsed = json.loads(value)
    except json.JSONDecodeError:
        return []
    return parsed if isinstance(parsed, list) else []


def _architecture_review_recommendation(metadata: dict[str, Any]) -> dict[str, Any]:
    verdict = metadata.get("review_verdict")
    required_changes = [str(change) for change in metadata.get("review_required_changes", []) if str(change).strip()]
    if verdict == "approve":
        return {
            "recommended_action": "approve_package",
            "recommended_reason": "The latest engineering-lead architecture review approved the package.",
        }
    if verdict == "request_changes":
        reason = "Engineering-lead review requested changes."
        if required_changes:
            reason = f"Engineering-lead review requested changes: {' '.join(required_changes)}"
        return {
            "recommended_action": "request_architecture_revision",
            "recommended_reason": reason,
            "required_changes": required_changes,
        }
    return {
        "recommended_action": "request_architecture_revision",
        "recommended_reason": "No approving architecture review is recorded; request a revision before sprint planning.",
    }


async def _run_subgraph_action(
    conn: DatabaseConnection,
    context: TraceContext,
    state: GraphState,
    project_id: str,
    *,
    action_type: str,
    graph_builder: Any,
    summary: str,
    extra_state: dict[str, Any] | None = None,
) -> MainTickActionResult:
    graph_result = await run_graph(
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
