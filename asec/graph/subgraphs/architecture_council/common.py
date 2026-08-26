from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from asec.graph import GraphState, NodeResult
from asec.planning.pm_clarifications import create_pm_clarification_turn
from asec.runtime.config import Config


def planning_node_result(node_name: str) -> NodeResult:
    return NodeResult(
        status="succeeded",
        summary=f"Architecture council node completed: {node_name}",
        output={"node": node_name},
    )


def approval_gate_result(state: GraphState) -> NodeResult:
    status = str(state.get("architecture_approval_status") or "approved")
    return NodeResult(
        status="blocked" if status == "unresolved" else "succeeded",
        summary=f"Architecture approval gate is {status}",
        output={"approval_status": status},
    )


def create_architecture_pm_clarifications(conn: DatabaseConnection, state: GraphState) -> NodeResult | None:
    questions = _string_list(state.get("architecture_questions_for_pm"))
    if not questions:
        return None
    config = _state_config(state)
    project_id = _state_project_id(state)
    source_prefix = str(state.get("architecture_clarification_source") or f"architecture_council:{project_id}")
    turn_ids = [
        create_pm_clarification_turn(
            conn,
            config,
            project_id=project_id,
            question=question,
            source=f"{source_prefix}:{index}",
            metadata={"origin": "architecture_council", "question_index": index},
            actor="engineering_lead",
        )
        for index, question in enumerate(questions, start=1)
    ]
    state["architecture_pm_clarification_turn_ids"] = turn_ids
    return NodeResult(
        status="blocked",
        summary=f"Architecture council requested {len(turn_ids)} PM clarification(s)",
        output={"pm_clarification_turn_ids": turn_ids, "questions_for_pm": questions},
        metadata={"pm_clarification_turn_ids": turn_ids, "question_count": len(questions)},
    )


def _state_config(state: GraphState) -> Config:
    config = state.get("config")
    if not isinstance(config, Config):
        raise ValueError("architecture council PM clarification requires state['config']")
    return config


def _state_project_id(state: GraphState) -> str:
    project_id = state.get("project_id")
    if not isinstance(project_id, str) or not project_id.strip():
        raise ValueError("architecture council PM clarification requires state['project_id']")
    return project_id


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]
