from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.audit import INSERT_AUDIT_EVENT, LIST_AUDIT_EVENTS


def insert_audit_event(
    conn: DatabaseConnection,
    *,
    event_id: str,
    actor: str,
    event_type: str,
    target_type: str,
    target_id: str,
    metadata_json: str,
    artifact_id: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_AUDIT_EVENT,
        (event_id, actor, event_type, target_type, target_id, metadata_json, artifact_id, created_at),
    )


def list_audit_events(conn: DatabaseConnection, *, limit: int) -> list[Any]:
    return list(conn.execute(LIST_AUDIT_EVENTS, (limit,)).fetchall())
