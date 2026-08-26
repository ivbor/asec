from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from .storage.repositories import sprint_planning as sprint_planning_repo


def require_sprint_planning_ready(conn: DatabaseConnection, architecture_package_id: str) -> sqlite3.Row:
    package = sprint_planning_repo.get_architecture_package(conn, architecture_package_id)
    if package is None:
        raise ValueError(f"architecture package not found: {architecture_package_id}")
    if package["status"] != "approved":
        raise ValueError("sprint planning requires an approved architecture package")
    requirements = sprint_planning_repo.get_requirements_approval_status(conn, package["project_id"])
    if requirements is None or requirements["approval_status"] != "approved":
        raise ValueError("sprint planning requires approved requirements")
    approval = sprint_planning_repo.get_approved_architecture_package_approval(conn, architecture_package_id)
    if approval is None:
        raise ValueError("sprint planning requires human architecture approval")
    return package
