from __future__ import annotations

from asec.graph import GraphDefinition, GraphEdge, GraphState, NodeResult

from .nodes.architecture_approval_gate import architecture_approval_gate_node
from .nodes.architecture_debate import architecture_debate_node
from .nodes.architecture_decision_record import architecture_decision_record_node
from .nodes.engineering_lead_analysis import engineering_lead_analysis_node
from .nodes.pm_context_summary import pm_context_summary_node
from .nodes.pm_constraints_review import pm_constraints_review_node
from .nodes.software_architect_proposal import software_architect_proposal_node


def build_architecture_council_graph() -> GraphDefinition:
    return GraphDefinition(
        name="architecture_council",
        start_node="pm_context_summary",
        nodes={
            "pm_context_summary": pm_context_summary_node,
            "engineering_lead_analysis": engineering_lead_analysis_node,
            "software_architect_proposal": software_architect_proposal_node,
            "pm_constraints_review": pm_constraints_review_node,
            "architecture_debate": architecture_debate_node,
            "architecture_decision_record": architecture_decision_record_node,
            "architecture_approval_gate": architecture_approval_gate_node,
        },
        edges=(
            GraphEdge("pm_context_to_engineering_lead", "pm_context_summary", "engineering_lead_analysis"),
            GraphEdge("engineering_lead_to_architect", "engineering_lead_analysis", "software_architect_proposal"),
            GraphEdge("architect_to_pm_constraints", "software_architect_proposal", "pm_constraints_review"),
            GraphEdge(
                "pm_constraints_to_debate",
                "pm_constraints_review",
                "architecture_debate",
                condition=_no_pm_clarification,
            ),
            GraphEdge("debate_to_decision_record", "architecture_debate", "architecture_decision_record"),
            GraphEdge("decision_record_to_approval_gate", "architecture_decision_record", "architecture_approval_gate"),
            GraphEdge(
                "approval_gate_to_debate",
                "architecture_approval_gate",
                "architecture_debate",
                condition=_architecture_unresolved,
            ),
        ),
    )


def _architecture_unresolved(result: NodeResult, _state: GraphState) -> bool:
    return result.output.get("approval_status") == "unresolved"


def _no_pm_clarification(result: NodeResult, _state: GraphState) -> bool:
    return not result.output.get("pm_clarification_turn_ids")
