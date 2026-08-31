from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from asec.control.projects import list_projects
from asec.control.storage.repositories.tasks import count_tasks_for_main_tick
from asec.control.workflow_gates import list_workflow_gates
from asec.runtime.constants import TASK_STATUSES
from asec.graph import GraphState, NodeResult, run_graph
from asec.graph.main.results import MainTickActionResult
from asec.graph.subgraphs.pm_interview import build_pm_interview_graph
from asec.tracing import TraceContext

from .common import append_actions, node_result, state_actor, state_config, state_project_id


def pm_interview_node(conn: DatabaseConnection, context: TraceContext, state: GraphState) -> NodeResult:
    actions: list[MainTickActionResult] = []
    for project_id in _target_project_ids(conn, state_project_id(state)):
        if _has_existing_task_work(conn, project_id) and not _has_open_pm_gate(conn, project_id):
            continue
        graph_result = run_graph(
            conn,
            build_pm_interview_graph(),
            state={"config": state_config(state), "project_id": project_id, "actor": state_actor(state)},
            trace_context=context,
            actor=state_actor(state),
        )
        actions.extend(_action_from_dict(action) for action in graph_result.state.get("pm_interview_actions", []))
    append_actions(state, actions)
    return node_result("pm_interview", actions)


def _target_project_ids(conn: DatabaseConnection, project_id: str | None) -> list[str]:
    if project_id is not None:
        return [project_id]
    return [row["id"] for row in list_projects(conn)]


def _has_existing_task_work(conn: DatabaseConnection, project_id: str) -> bool:
    return any(
        count_tasks_for_main_tick(conn, project_id=project_id, status=status) > 0
        for status in TASK_STATUSES
    )


def _has_open_pm_gate(conn: DatabaseConnection, project_id: str) -> bool:
    return any(
        gate["target_type"] == "pm_interview_turn"
        and gate["gate_type"] in {"architecture_clarification", "sprint_clarification", "requirements_approval"}
        for gate in list_workflow_gates(conn, project_id=project_id, status="open")
    )


def _action_from_dict(action: dict[str, Any]) -> MainTickActionResult:
    return MainTickActionResult(
        action_type=action["action_type"],
        target_type=action["target_type"],
        target_id=action["target_id"],
        status=action["status"],
        summary=action["summary"],
        metadata=action.get("metadata", {}),
    )
