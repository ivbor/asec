from __future__ import annotations

from asec.graph import GraphDefinition, GraphEdge, GraphState, NodeResult

from .nodes.assign_owners import assign_owners_node
from .nodes.capability_requirement_extraction import capability_requirement_extraction_node
from .nodes.engineering_lead_generates_candidate_tasks import engineering_lead_generates_candidate_tasks_node
from .nodes.estimate_sprint_capacity import estimate_sprint_capacity_node
from .nodes.pm_reviews_scope import pm_reviews_scope_node
from .nodes.review_architecture import review_architecture_node
from .nodes.review_previous_sprint_results import review_previous_sprint_results_node
from .nodes.review_project_goal import review_project_goal_node
from .nodes.sprint_plan_approval import sprint_plan_approval_node


def build_sprint_planning_graph() -> GraphDefinition:
    return GraphDefinition(
        name="sprint_planning",
        start_node="review_project_goal",
        nodes={
            "review_project_goal": review_project_goal_node,
            "review_architecture": review_architecture_node,
            "review_previous_sprint_results": review_previous_sprint_results_node,
            "engineering_lead_generates_candidate_tasks": engineering_lead_generates_candidate_tasks_node,
            "pm_reviews_scope": pm_reviews_scope_node,
            "estimate_sprint_capacity": estimate_sprint_capacity_node,
            "assign_owners": assign_owners_node,
            "capability_requirement_extraction": capability_requirement_extraction_node,
            "sprint_plan_approval": sprint_plan_approval_node,
        },
        edges=(
            GraphEdge("goal_to_architecture", "review_project_goal", "review_architecture"),
            GraphEdge("architecture_to_previous_sprint", "review_architecture", "review_previous_sprint_results"),
            GraphEdge(
                "previous_sprint_to_candidate_tasks",
                "review_previous_sprint_results",
                "engineering_lead_generates_candidate_tasks",
            ),
            GraphEdge("candidate_tasks_to_pm_scope", "engineering_lead_generates_candidate_tasks", "pm_reviews_scope"),
            GraphEdge(
                "pm_scope_to_capacity",
                "pm_reviews_scope",
                "estimate_sprint_capacity",
                condition=_no_pm_clarification,
            ),
            GraphEdge("capacity_to_assign_owners", "estimate_sprint_capacity", "assign_owners"),
            GraphEdge("assign_owners_to_capabilities", "assign_owners", "capability_requirement_extraction"),
            GraphEdge("capabilities_to_approval", "capability_requirement_extraction", "sprint_plan_approval"),
            GraphEdge(
                "approval_to_candidate_tasks",
                "sprint_plan_approval",
                "engineering_lead_generates_candidate_tasks",
                condition=_needs_revision,
            ),
        ),
    )


def _needs_revision(result: NodeResult, _state: GraphState) -> bool:
    return result.output.get("approval_status") == "needs_revision"


def _no_pm_clarification(result: NodeResult, _state: GraphState) -> bool:
    return not result.output.get("pm_clarification_turn_ids")
