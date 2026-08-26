from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.sprint_planning import (
    SELECT_APPROVED_ARCHITECTURE_PACKAGE_APPROVAL,
    SELECT_ARCHITECTURE_PACKAGE_BY_ID,
    SELECT_REQUIREMENTS_APPROVAL_STATUS_BY_PROJECT,
)


def get_architecture_package(conn: DatabaseConnection, architecture_package_id: str) -> Any | None:
    return conn.execute(SELECT_ARCHITECTURE_PACKAGE_BY_ID, (architecture_package_id,)).fetchone()


def get_requirements_approval_status(conn: DatabaseConnection, project_id: str) -> Any | None:
    return conn.execute(SELECT_REQUIREMENTS_APPROVAL_STATUS_BY_PROJECT, (project_id,)).fetchone()


def get_approved_architecture_package_approval(conn: DatabaseConnection, architecture_package_id: str) -> Any | None:
    return conn.execute(SELECT_APPROVED_ARCHITECTURE_PACKAGE_APPROVAL, (architecture_package_id,)).fetchone()
