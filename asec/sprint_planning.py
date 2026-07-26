from __future__ import annotations

import sqlite3


def require_sprint_planning_ready(conn: sqlite3.Connection, architecture_package_id: str) -> sqlite3.Row:
    package = conn.execute(
        "SELECT * FROM architecture_packages WHERE id = ?",
        (architecture_package_id,),
    ).fetchone()
    if package is None:
        raise ValueError(f"architecture package not found: {architecture_package_id}")
    if package["status"] != "approved":
        raise ValueError("sprint planning requires an approved architecture package")
    requirements = conn.execute(
        "SELECT approval_status FROM requirements WHERE project_id = ?",
        (package["project_id"],),
    ).fetchone()
    if requirements is None or requirements["approval_status"] != "approved":
        raise ValueError("sprint planning requires approved requirements")
    approval = conn.execute(
        """
        SELECT id FROM approvals
        WHERE target_type = 'architecture_package'
          AND target_id = ?
          AND decision = 'approved'
        LIMIT 1
        """,
        (architecture_package_id,),
    ).fetchone()
    if approval is None:
        raise ValueError("sprint planning requires human architecture approval")
    return package
