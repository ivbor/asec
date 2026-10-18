from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.control.models import WorkflowGateCreate
from asec.control.workflow_gates import ensure_workflow_gate
from asec.model_clients.base import ModelClient
from asec.planning.sprint_generation import generate_sprint_plan_from_model
from asec.runtime.config import Config
from asec.tracing import TraceContext

from ..common import planning_node_result


async def engineering_lead_generates_candidate_tasks_node(
    conn: DatabaseConnection,
    _context: TraceContext,
    state: GraphState,
) -> NodeResult:
    sprint_client = _client_from_state(state)
    if sprint_client is None:
        return planning_node_result("engineering_lead_generates_candidate_tasks")
    result = await generate_sprint_plan_from_model(
        conn,
        _config_from_state(state),
        project_id=_project_id_from_state(state),
        client=sprint_client,
    )
    state["sprint_generation_result"] = result
    if result.sprint_plan_id:
        ensure_workflow_gate(
            conn,
            _config_from_state(state),
            WorkflowGateCreate(
                project_id=_project_id_from_state(state),
                gate_type="sprint_approval",
                source="sprint_planning.engineering_lead_generates_candidate_tasks",
                source_id=result.capability_report_id,
                target_type="sprint_plan",
                target_id=result.sprint_plan_id,
                owner="operator",
                reason="Sprint plan requires operator approval before task execution.",
                allowed_actions=["approve_sprint_plan"],
                recommended_action="approve_sprint_plan",
                metadata={
                    "task_candidate_ids": result.task_candidate_ids,
                    "capability_report_id": result.capability_report_id,
                    "model_invocation_ids": result.model_invocation_ids,
                },
            ),
            actor=str(state.get("actor") or "orchestrator"),
        )
    return NodeResult(
        status="blocked" if result.status == "blocked" else "succeeded",
        summary=result.summary,
        output={
            "status": result.status,
            "sprint_plan_id": result.sprint_plan_id,
            "task_candidate_ids": result.task_candidate_ids,
            "capability_report_id": result.capability_report_id,
            "model_invocation_ids": result.model_invocation_ids,
            "blockers": result.blockers,
            "risks": result.risks,
        },
        metadata={
            "status": result.status,
            "sprint_plan_id": result.sprint_plan_id,
            "task_candidate_count": len(result.task_candidate_ids),
            "capability_report_id": result.capability_report_id,
            "model_invocation_ids": result.model_invocation_ids,
        },
    )


def _client_from_state(state: GraphState) -> ModelClient | None:
    factory = state.get("sprint_planner_client_factory")
    if factory is None:
        return None
    if not callable(factory):
        raise ValueError("state['sprint_planner_client_factory'] must be callable when provided")
    return factory()


def _config_from_state(state: GraphState) -> Config:
    config = state.get("config")
    if not isinstance(config, Config):
        raise ValueError("sprint generation requires state['config']")
    return config


def _project_id_from_state(state: GraphState) -> str:
    project_id = state.get("project_id")
    if not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("sprint generation requires state['project_id']")
    return project_id
