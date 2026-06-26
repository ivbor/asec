from __future__ import annotations

import sqlite3
import uuid

from .artifacts import now
from .audit import record_event
from .config import Config


def upsert_capability(
    conn: sqlite3.Connection,
    *,
    name: str,
    kind: str,
    status: str,
    project_id: str | None = None,
    scope: str | None = None,
    risk_level: str = "low",
    approval_required: bool = False,
    configured_by: str | None = None,
    config: Config | None = None,
    actor: str = "operator",
) -> str:
    existing = conn.execute(
        "SELECT id FROM capabilities WHERE project_id IS ? AND name = ?",
        (project_id, name),
    ).fetchone()
    cap_id = existing["id"] if existing else str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO capabilities
            (id, project_id, name, kind, status, scope, risk_level, approval_required, configured_by, last_checked_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        ON CONFLICT(project_id, name) DO UPDATE SET
            kind = excluded.kind,
            status = excluded.status,
            scope = excluded.scope,
            risk_level = excluded.risk_level,
            approval_required = excluded.approval_required,
            configured_by = excluded.configured_by,
            last_checked_at = excluded.last_checked_at
        """,
        (cap_id, project_id, name, kind, status, scope, risk_level, int(approval_required), configured_by, now()),
    )
    if config is not None:
        record_event(
            conn,
            config,
            actor=actor,
            event_type="capability.checked",
            target_type="capability",
            target_id=cap_id,
            metadata={"name": name, "kind": kind, "status": status, "project_id": project_id},
        )
    return cap_id


def list_capabilities(conn: sqlite3.Connection, project_id: str | None = None) -> list[sqlite3.Row]:
    if project_id is None:
        return list(conn.execute("SELECT * FROM capabilities ORDER BY name").fetchall())
    return list(conn.execute("SELECT * FROM capabilities WHERE project_id = ? ORDER BY name", (project_id,)).fetchall())
