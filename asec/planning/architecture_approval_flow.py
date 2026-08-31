from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from dataclasses import dataclass

from asec.runtime.config import Config
from asec.control.workflow_gates import resolve_workflow_gates_for_target

from .architecture import approve_architecture_package
from .architecture_versions import create_architecture_package_revision, list_architecture_package_revisions
from .models import ArchitecturePackageRevisionCreate


@dataclass(frozen=True)
class ArchitectureApprovalFlowResult:
    package_id: str
    revision_id: str
    approval_changed: bool
    revision_created: bool

    def to_dict(self) -> dict[str, object]:
        return {
            "package_id": self.package_id,
            "revision_id": self.revision_id,
            "approval_changed": self.approval_changed,
            "revision_created": self.revision_created,
        }


def approve_architecture_for_sprint_planning(
    conn: DatabaseConnection,
    config: Config,
    package_id: str,
    *,
    actor: str = "operator",
    reason: str | None = None,
) -> ArchitectureApprovalFlowResult:
    approval_changed = approve_architecture_package(
        conn,
        config,
        package_id,
        actor=actor,
        reason=reason,
    )
    resolve_workflow_gates_for_target(
        conn,
        config,
        target_type="architecture_package",
        target_id=package_id,
        resolved_by=actor,
        resolution="approved_for_sprint_planning",
    )
    existing_revision_id = _latest_revision_id(conn, package_id)
    if existing_revision_id is not None:
        return ArchitectureApprovalFlowResult(
            package_id=package_id,
            revision_id=existing_revision_id,
            approval_changed=approval_changed,
            revision_created=False,
        )
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
        actor=actor,
    )
    return ArchitectureApprovalFlowResult(
        package_id=package_id,
        revision_id=revision_id,
        approval_changed=approval_changed,
        revision_created=True,
    )


def _latest_revision_id(conn: DatabaseConnection, package_id: str) -> str | None:
    revisions = list_architecture_package_revisions(conn, architecture_package_id=package_id)
    if not revisions:
        return None
    return revisions[-1]["id"]
