from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .artifacts import now, write_artifact
from .config import Config


def record_event(
    conn: sqlite3.Connection,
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
    conn.execute(
        """
        INSERT INTO audit_events
            (id, actor, event_type, target_type, target_id, metadata, artifact_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (event_id, actor, event_type, target_type, target_id, json.dumps(payload, sort_keys=True), artifact_id, now()),
    )
    return event_id


def list_events(conn: sqlite3.Connection, limit: int = 20) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT * FROM audit_events ORDER BY created_at DESC LIMIT ?",
            (limit,),
        ).fetchall()
    )

