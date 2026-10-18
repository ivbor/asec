from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from .artifacts import now, write_artifact
from ..runtime.config import Config
from ..storage.retries import is_database_locked_error
from .storage.repositories.audit import insert_audit_event, list_audit_events


def record_event(
    conn: DatabaseConnection,
    config: Config,
    *,
    actor: str,
    event_type: str,
    target_type: str,
    target_id: str,
    metadata: dict[str, Any] | None = None,
) -> str:
    event_id = str(uuid.uuid4())
    payload = metadata or {}
    try:
        artifact_id = write_artifact(
            conn,
            config,
            "audit_event",
            {
                "id": event_id,
                "actor": actor,
                "event_type": event_type,
                "target_type": target_type,
                "target_id": target_id,
                "metadata": payload,
            },
            created_by=actor,
        )
        insert_audit_event(
            conn,
            event_id=event_id,
            actor=actor,
            event_type=event_type,
            target_type=target_type,
            target_id=target_id,
            metadata_json=json.dumps(payload, sort_keys=True),
            artifact_id=artifact_id,
            created_at=now(),
        )
    except sqlite3.OperationalError as exc:
        if not is_database_locked_error(exc):
            raise
    return event_id


def list_events(conn: DatabaseConnection, limit: int = 20) -> list[sqlite3.Row]:
    return list_audit_events(conn, limit=limit)
