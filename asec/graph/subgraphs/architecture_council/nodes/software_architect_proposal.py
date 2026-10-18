from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph import GraphState, NodeResult
from asec.control.models import WorkflowGateCreate
from asec.control.workflow_gates import ensure_workflow_gate
from asec.model_clients.base import ModelClient
from asec.planning.architecture_generation import generate_architecture_from_model
from asec.runtime.config import Config
from asec.tracing import TraceContext

from ..common import planning_node_result


async def software_architect_proposal_node(conn: DatabaseConnection, _context: TraceContext, state: GraphState) -> NodeResult:
    architect_client = _client_from_state(state, "architecture_client_factory")
    if architect_client is None:
        return planning_node_result("software_architect_proposal")
    lead_client = _client_from_state(state, "engineering_lead_client_factory") or architect_client
    result = await generate_architecture_from_model(
        conn,
        _config_from_state(state),
        project_id=_project_id_from_state(state),
        architect_client=architect_client,
        engineering_lead_client=lead_client,
        allow_existing_package=bool(state.get("allow_architecture_reentry_revision")),
    )
    state["architecture_generation_result"] = result
    if result.questions_for_pm:
        state["architecture_questions_for_pm"] = result.questions_for_pm
    if result.package_id:
        ensure_workflow_gate(
            conn,
            _config_from_state(state),
            WorkflowGateCreate(
                project_id=_project_id_from_state(state),
                gate_type="architecture_review",
                source="architecture_council.software_architect_proposal",
                source_id=result.review_id,
                target_type="architecture_package",
                target_id=result.package_id,
                owner="operator",
                reason="Architecture package requires operator review before sprint planning.",
                allowed_actions=["approve_package", "request_architecture_revision"],
                recommended_action="approve_package" if result.status == "done" else "request_architecture_revision",
                metadata={"review_id": result.review_id, "model_invocation_ids": result.model_invocation_ids},
            ),
            actor=str(state.get("actor") or "orchestrator"),
        )
    return NodeResult(
        status="blocked" if result.status == "blocked" else "succeeded",
        summary=result.summary,
        output={
            "status": result.status,
            "package_id": result.package_id,
            "decision_ids": result.decision_ids,
            "team_boundary_ids": result.team_boundary_ids,
            "review_id": result.review_id,
            "model_invocation_ids": result.model_invocation_ids,
            "blockers": result.blockers,
            "questions_for_pm": result.questions_for_pm,
        },
        metadata={
            "status": result.status,
            "package_id": result.package_id,
            "review_id": result.review_id,
            "model_invocation_ids": result.model_invocation_ids,
        },
    )


def _client_from_state(state: GraphState, key: str) -> ModelClient | None:
    factory = state.get(key)
    if factory is None:
        return None
    if not callable(factory):
        raise ValueError(f"state['{key}'] must be callable when provided")
    return factory()


def _config_from_state(state: GraphState) -> Config:
    config = state.get("config")
    if not isinstance(config, Config):
        raise ValueError("architecture generation requires state['config']")
    return config


def _project_id_from_state(state: GraphState) -> str:
    project_id = state.get("project_id")
    if not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("architecture generation requires state['project_id']")
    return project_id
