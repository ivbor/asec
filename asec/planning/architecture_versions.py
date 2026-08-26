from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import uuid

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.planning.models import ArchitecturePackageRevisionCreate
from .storage.repositories import architecture as architecture_repo


def create_architecture_package_revision(
    conn: DatabaseConnection,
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
    architecture_repo.insert_architecture_package_revision(
        conn,
        revision_id=revision_id,
        architecture_package_id=revision.architecture_package_id,
        project_id=package["project_id"],
        version=version,
        supersedes_package_id=revision.supersedes_package_id,
        requirements_history_id=requirements_history_id,
        approval_id=approval_id,
        created_at=now(),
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


def get_architecture_package_revision(conn: DatabaseConnection, revision_id: str) -> sqlite3.Row:
    row = architecture_repo.get_architecture_package_revision(conn, revision_id)
    if row is None:
        raise ValueError(f"architecture package revision not found: {revision_id}")
    return row


def list_architecture_package_revisions(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    architecture_package_id: str | None = None,
) -> list[sqlite3.Row]:
    return architecture_repo.list_architecture_package_revisions(
        conn,
        project_id=project_id,
        architecture_package_id=architecture_package_id,
    )


def _require_approved_package(conn: DatabaseConnection, package_id: str) -> sqlite3.Row:
    row = architecture_repo.get_architecture_package(conn, package_id)
    if row is None:
        raise ValueError(f"architecture package not found: {package_id}")
    if row["status"] != "approved":
        raise ValueError("architecture package revision requires approved architecture package")
    return row


def _latest_package_approval_id(conn: DatabaseConnection, package_id: str) -> str | None:
    return architecture_repo.get_latest_architecture_package_approval_id(conn, package_id)


def _require_approval(conn: DatabaseConnection, approval_id: str, package_id: str) -> None:
    if not architecture_repo.has_matching_architecture_package_approval(
        conn,
        approval_id=approval_id,
        package_id=package_id,
    ):
        raise ValueError("architecture package revision requires matching human architecture approval")


def _require_same_project_package(conn: DatabaseConnection, package_id: str, project_id: str) -> None:
    row_project_id = architecture_repo.get_architecture_package_project_id(conn, package_id)
    if row_project_id is None:
        raise ValueError(f"architecture package not found: {package_id}")
    if row_project_id != project_id:
        raise ValueError("superseded architecture package must belong to the same project")


def _next_project_version(conn: DatabaseConnection, project_id: str) -> int:
    return architecture_repo.get_next_architecture_package_version(conn, project_id)
