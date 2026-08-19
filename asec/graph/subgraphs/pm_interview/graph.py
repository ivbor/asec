from __future__ import annotations

from asec.graph import GraphDefinition, GraphEdge, GraphState, NodeResult

from .nodes.ask_client_questions import ask_client_questions_node
from .nodes.receive_client_answer import receive_client_answer_node
from .nodes.requirements_completeness_check import requirements_completeness_check_node
from .nodes.summarize_requirements import summarize_requirements_node
from .nodes.wait_for_requirements_approval import wait_for_requirements_approval_node


def build_pm_interview_graph() -> GraphDefinition:
    return GraphDefinition(
        name="pm_interview",
        start_node="requirements_completeness_check",
        nodes={
            "requirements_completeness_check": requirements_completeness_check_node,
            "receive_client_answer": receive_client_answer_node,
            "ask_client_questions": ask_client_questions_node,
            "summarize_requirements": summarize_requirements_node,
            "wait_for_requirements_approval": wait_for_requirements_approval_node,
        },
        edges=(
            GraphEdge(
                "check_to_receive_client_answer",
                "requirements_completeness_check",
                "receive_client_answer",
                condition=_has_pending_answers,
            ),
            GraphEdge(
                "check_to_ask_client_questions",
                "requirements_completeness_check",
                "ask_client_questions",
                condition=_needs_questions,
            ),
            GraphEdge(
                "check_to_summarize_requirements",
                "requirements_completeness_check",
                "summarize_requirements",
                condition=_needs_summary,
            ),
            GraphEdge(
                "check_to_wait_for_requirements_approval",
                "requirements_completeness_check",
                "wait_for_requirements_approval",
                condition=_waits_for_approval,
            ),
            GraphEdge(
                "summarize_to_wait_for_requirements_approval",
                "summarize_requirements",
                "wait_for_requirements_approval",
            ),
        ),
    )


def _has_pending_answers(result: NodeResult, _state: GraphState) -> bool:
    return result.output.get("approval_status") != "approved" and bool(result.output.get("pending_turn_ids"))


def _needs_questions(result: NodeResult, _state: GraphState) -> bool:
    return not result.output.get("complete") and not result.output.get("pending_turn_ids")


def _needs_summary(result: NodeResult, _state: GraphState) -> bool:
    return bool(result.output.get("complete")) and result.output.get("approval_status") != "approved" and not result.output.get("summary")


def _waits_for_approval(result: NodeResult, _state: GraphState) -> bool:
    return bool(result.output.get("complete")) and result.output.get("approval_status") != "approved" and bool(result.output.get("summary"))
