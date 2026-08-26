from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.capabilities import (
    INSERT_CAPABILITY,
    SELECT_ALL_CAPABILITIES,
    SELECT_GLOBAL_CAPABILITY_BY_NAME,
    SELECT_PROJECT_CAPABILITIES,
    SELECT_PROJECT_CAPABILITY_BY_NAME,
    UPDATE_CAPABILITY,
)


def get_capability_id_by_name(conn: DatabaseConnection, *, name: str, project_id: str | None) -> str | None:
    if project_id is None:
        row = conn.execute(SELECT_GLOBAL_CAPABILITY_BY_NAME, (name,)).fetchone()
    else:
        row = conn.execute(SELECT_PROJECT_CAPABILITY_BY_NAME, (project_id, name)).fetchone()
    return row["id"] if row is not None else None


def insert_capability(
    conn: DatabaseConnection,
    *,
    capability_id: str,
    project_id: str | None,
    name: str,
    kind: str,
    status: str,
    scope: str | None,
    risk_level: str,
    approval_required: bool,
    configured_by: str | None,
    last_checked_at: str,
) -> None:
    conn.execute(
        INSERT_CAPABILITY,
        (
            capability_id,
            project_id,
            name,
            kind,
            status,
            scope,
            risk_level,
            int(approval_required),
            configured_by,
            last_checked_at,
        ),
    )


def update_capability(
    conn: DatabaseConnection,
    *,
    capability_id: str,
    kind: str,
    status: str,
    scope: str | None,
    risk_level: str,
    approval_required: bool,
    configured_by: str | None,
    last_checked_at: str,
) -> None:
    conn.execute(
        UPDATE_CAPABILITY,
        (
            kind,
            status,
            scope,
            risk_level,
            int(approval_required),
            configured_by,
            last_checked_at,
            capability_id,
        ),
    )


def list_capabilities(conn: DatabaseConnection, project_id: str | None = None) -> list[Any]:
    if project_id is None:
        return list(conn.execute(SELECT_ALL_CAPABILITIES).fetchall())
    return list(conn.execute(SELECT_PROJECT_CAPABILITIES, (project_id,)).fetchall())
