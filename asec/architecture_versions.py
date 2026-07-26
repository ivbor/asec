from __future__ import annotations

import sqlite3
import uuid

from .artifacts import now
from .audit import record_event
from .config import Config
from .models import ArchitecturePackageRevisionCreate


def create_architecture_package_revision(
    conn: sqlite3.Connection,
    config: Config,
    revision: ArchitecturePackageRevisionCreate,
    *,
    actor: str = "operator",
) -> str:
    revision.validate()
    package = _require_approved_package(conn, revision.architecture_package_id)
    approval_id = revision.approval_id or _latest_package_approval_id(conn, revision.architecture_package_id)
    if approval_id is None:
        raise ValueError("architecture package revision requires human architecture approval")
    _require_approval(conn, approval_id, revision.architecture_package_id)
    if revision.supersedes_package_id is not None:
        _require_same_project_package(conn, revision.supersedes_package_id, package["project_id"])
    version = _next_project_version(conn, package["project_id"])
    revision_id = str(uuid.uuid4())
    requirements_history_id = revision.requirements_history_id or package["requirements_history_id"]
    conn.execute(
        """
        INSERT INTO architecture_package_revisions
            (id, architecture_package_id, project_id, version, supersedes_package_id,
             requirements_history_id, approval_id, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            revision_id,
            revision.architecture_package_id,
            package["project_id"],
            version,
            revision.supersedes_package_id,
            requirements_history_id,
            approval_id,
            now(),
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="architecture_package_revision.created",
        target_type="architecture_package_revision",
        target_id=revision_id,
        metadata={
            "architecture_package_id": revision.architecture_package_id,
            "project_id": package["project_id"],
            "version": version,
            "supersedes_package_id": revision.supersedes_package_id,
        },
    )
    return revision_id


def get_architecture_package_revision(conn: sqlite3.Connection, revision_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM architecture_package_revisions WHERE id = ?", (revision_id,)).fetchone()
    if row is None:
        raise ValueError(f"architecture package revision not found: {revision_id}")
    return row


def list_architecture_package_revisions(
    conn: sqlite3.Connection,
    *,
    project_id: str | None = None,
    architecture_package_id: str | None = None,
) -> list[sqlite3.Row]:
    clauses: list[str] = []
    params: list[str] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    if architecture_package_id is not None:
        clauses.append("architecture_package_id = ?")
        params.append(architecture_package_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(
        conn.execute(
            f"SELECT * FROM architecture_package_revisions {where} ORDER BY project_id, version",
            params,
        ).fetchall()
    )


def _require_approved_package(conn: sqlite3.Connection, package_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM architecture_packages WHERE id = ?", (package_id,)).fetchone()
    if row is None:
        raise ValueError(f"architecture package not found: {package_id}")
    if row["status"] != "approved":
        raise ValueError("architecture package revision requires approved architecture package")
    return row


def _latest_package_approval_id(conn: sqlite3.Connection, package_id: str) -> str | None:
    row = conn.execute(
        """
        SELECT id FROM approvals
        WHERE target_type = 'architecture_package'
          AND target_id = ?
          AND decision = 'approved'
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (package_id,),
    ).fetchone()
    return None if row is None else row["id"]


def _require_approval(conn: sqlite3.Connection, approval_id: str, package_id: str) -> None:
    row = conn.execute(
        """
        SELECT id FROM approvals
        WHERE id = ?
          AND target_type = 'architecture_package'
          AND target_id = ?
          AND decision = 'approved'
        """,
        (approval_id, package_id),
    ).fetchone()
    if row is None:
        raise ValueError("architecture package revision requires matching human architecture approval")


def _require_same_project_package(conn: sqlite3.Connection, package_id: str, project_id: str) -> None:
    row = conn.execute("SELECT project_id FROM architecture_packages WHERE id = ?", (package_id,)).fetchone()
    if row is None:
        raise ValueError(f"architecture package not found: {package_id}")
    if row["project_id"] != project_id:
        raise ValueError("superseded architecture package must belong to the same project")


def _next_project_version(conn: sqlite3.Connection, project_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(version), 0) + 1 AS next_version FROM architecture_package_revisions WHERE project_id = ?",
        (project_id,),
    ).fetchone()
    return int(row["next_version"])
