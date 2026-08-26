from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from asec.graph.main.results import MainTickActionResult
from asec.monitoring.audit import record_event
from asec.monitoring.runtime_logs import RuntimeLogCreate, record_runtime_log
from asec.runtime.config import Config
from asec.storage.db import transaction


def record_tick(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str | None,
    actor: str,
    actions: list[MainTickActionResult],
) -> None:
    with transaction(conn):
        for action in actions:
            record_runtime_log(
                conn,
                config,
                RuntimeLogCreate(
                    project_id=project_id,
                    log_type="node_step",
                    node_name=_node_name_for_action(action.action_type),
                    action_type=action.action_type,
                    target_type=action.target_type,
                    target_id=action.target_id,
                    status=action.status,
                    summary=action.summary,
                    arguments_summary={
                        "target_type": action.target_type,
                        "target_id": action.target_id,
                    },
                    payload={
                        "action": action.__dict__,
                    },
                    metadata=action.metadata,
                ),
                actor=actor,
            )
        record_runtime_log(
            conn,
            config,
            RuntimeLogCreate(
                project_id=project_id,
                log_type="main_tick",
                node_name="main_tick",
                action_type="main_tick.completed",
                target_type="project" if project_id is not None else "workspace",
                target_id=project_id or "all",
                status="completed",
                summary=f"completed main tick with {len(actions)} action(s)",
                arguments_summary={"project_id": project_id},
                payload={
                    "actions": [action.__dict__ for action in actions],
                },
                metadata=_tick_counts(actions),
            ),
            actor=actor,
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="main_tick.completed",
            target_type="project" if project_id is not None else "workspace",
            target_id=project_id or "all",
            metadata=_tick_counts(actions),
        )


def _tick_counts(actions: list[MainTickActionResult]) -> dict[str, int]:
    return {
        "action_count": len(actions),
        "done_count": len([action for action in actions if action.status == "done"]),
        "skipped_count": len([action for action in actions if action.status == "skipped"]),
        "failed_count": len([action for action in actions if action.status == "failed"]),
    }


def _node_name_for_action(action_type: str) -> str:
    if action_type.startswith("code_map."):
        return "code_intelligence"
    if action_type.startswith("task_context."):
        return "context_assembler"
    if action_type.startswith("task."):
        return "task_lifecycle"
    if action_type.startswith("code_audit."):
        return "engineering_lead"
    if action_type.startswith("worker.") or action_type.startswith("worker_"):
        return "worker_dispatcher"
    return "main_tick"
