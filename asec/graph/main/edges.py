from __future__ import annotations

from asec.graph import GraphEdge, GraphState, NodeResult


def _dispatch_enabled(_result: NodeResult, state: GraphState) -> bool:
    return bool(state.get("dispatch_workers"))


MAIN_TICK_EDGES: tuple[GraphEdge, ...] = (
    GraphEdge("pm_interview_to_planning_subgraphs", "pm_interview", "planning_subgraphs"),
    GraphEdge("planning_subgraphs_to_scan", "planning_subgraphs", "scan_code_maps"),
    GraphEdge("scan_to_context", "scan_code_maps", "assemble_task_contexts"),
    GraphEdge("context_to_ready", "assemble_task_contexts", "promote_ready_tasks"),
    GraphEdge("ready_to_review", "promote_ready_tasks", "review_worker_results"),
    GraphEdge("review_to_finalize", "review_worker_results", "finalize_subloops"),
    GraphEdge("finalize_to_escalate", "finalize_subloops", "escalate_subloops"),
    GraphEdge("escalate_to_code_audit_gate", "escalate_subloops", "gate_code_audits"),
    GraphEdge(
        "code_audit_gate_to_dispatch",
        "gate_code_audits",
        "dispatch_workers",
        condition=_dispatch_enabled,
    ),
)
