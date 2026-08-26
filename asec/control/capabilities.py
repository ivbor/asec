from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import uuid

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from .storage.repositories import capabilities as capability_repo


def upsert_capability(
    conn: DatabaseConnection,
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
    existing_id = capability_repo.get_capability_id_by_name(conn, name=name, project_id=project_id)
    cap_id = existing_id or str(uuid.uuid4())
    checked_at = now()
    if existing_id is not None:
        capability_repo.update_capability(
            conn,
            capability_id=cap_id,
            kind=kind,
            status=status,
            scope=scope,
            risk_level=risk_level,
            approval_required=approval_required,
            configured_by=configured_by,
            last_checked_at=checked_at,
        )
    else:
        capability_repo.insert_capability(
            conn,
            capability_id=cap_id,
            project_id=project_id,
            name=name,
            kind=kind,
            status=status,
            scope=scope,
            risk_level=risk_level,
            approval_required=approval_required,
            configured_by=configured_by,
            last_checked_at=checked_at,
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


def list_capabilities(conn: DatabaseConnection, project_id: str | None = None) -> list[sqlite3.Row]:
    return capability_repo.list_capabilities(conn, project_id)
