from __future__ import annotations

import json
import sqlite3
import uuid

from .approvals import create_approval
from .artifacts import now
from .audit import record_event
from .config import Config
from .constants import ARCHITECTURE_DECISION_STATUSES
from .models import ApprovalCreate, ArchitectureDecisionCreate, ArchitecturePackageCreate, ArchitecturePackageUpdate


def create_architecture_package(
    conn: sqlite3.Connection,
    config: Config,
    package: ArchitecturePackageCreate,
    *,
    actor: str = "operator",
) -> str:
    package.validate()
    _require_approved_requirements(conn, package.project_id)
    requirements_history_id = package.requirements_history_id or _latest_requirements_history_id(conn, package.project_id)
    package_id = str(uuid.uuid4())
    timestamp = now()
    conn.execute(
        """
        INSERT INTO architecture_packages
            (id, project_id, requirements_history_id, status, summary, stack_direction,
             data_model_direction, api_boundaries, testing_strategy, deployment_assumptions,
             security_assumptions, observability_assumptions, integration_list,
             approved_by, approved_at, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            package_id,
            package.project_id,
            requirements_history_id,
            "draft",
            package.summary,
            package.stack_direction,
            package.data_model_direction,
            json.dumps(package.api_boundaries),
            package.testing_strategy,
            json.dumps(package.deployment_assumptions),
            json.dumps(package.security_assumptions),
            json.dumps(package.observability_assumptions),
            json.dumps(package.integration_list),
            None,
            None,
            timestamp,
            timestamp,
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="architecture_package.created",
        target_type="architecture_package",
        target_id=package_id,
        metadata={"project_id": package.project_id, "status": "draft"},
    )
    return package_id


def get_architecture_package(conn: sqlite3.Connection, package_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM architecture_packages WHERE id = ?", (package_id,)).fetchone()
    if row is None:
        raise ValueError(f"architecture package not found: {package_id}")
    return row


def list_architecture_packages(conn: sqlite3.Connection, project_id: str | None = None) -> list[sqlite3.Row]:
    if project_id is None:
        return list(conn.execute("SELECT * FROM architecture_packages ORDER BY created_at DESC").fetchall())
    return list(
        conn.execute(
            "SELECT * FROM architecture_packages WHERE project_id = ? ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()
    )


def update_architecture_package(
    conn: sqlite3.Connection,
    config: Config,
    update: ArchitecturePackageUpdate,
    *,
    actor: str = "operator",
) -> bool:
    update.validate()
    current = get_architecture_package(conn, update.package_id)
    values = {
        "summary": current["summary"],
        "stack_direction": current["stack_direction"],
        "data_model_direction": current["data_model_direction"],
        "api_boundaries": json.loads(current["api_boundaries"]),
        "testing_strategy": current["testing_strategy"],
        "deployment_assumptions": json.loads(current["deployment_assumptions"]),
        "security_assumptions": json.loads(current["security_assumptions"]),
        "observability_assumptions": json.loads(current["observability_assumptions"]),
        "integration_list": json.loads(current["integration_list"]),
    }
    updated_values = dict(values)
    for field in updated_values:
        incoming = getattr(update, field)
        if incoming is not None:
            updated_values[field] = incoming
    if updated_values == values:
        return False
    ArchitecturePackageCreate(
        project_id=current["project_id"],
        requirements_history_id=current["requirements_history_id"],
        summary=updated_values["summary"],
        stack_direction=updated_values["stack_direction"],
        data_model_direction=updated_values["data_model_direction"],
        api_boundaries=updated_values["api_boundaries"],
        testing_strategy=updated_values["testing_strategy"],
        deployment_assumptions=updated_values["deployment_assumptions"],
        security_assumptions=updated_values["security_assumptions"],
        observability_assumptions=updated_values["observability_assumptions"],
        integration_list=updated_values["integration_list"],
    ).validate()
    conn.execute(
        """
        UPDATE architecture_packages SET
            summary = ?,
            stack_direction = ?,
            data_model_direction = ?,
            api_boundaries = ?,
            testing_strategy = ?,
            deployment_assumptions = ?,
            security_assumptions = ?,
            observability_assumptions = ?,
            integration_list = ?,
            updated_at = ?
        WHERE id = ?
        """,
        (
            updated_values["summary"],
            updated_values["stack_direction"],
            updated_values["data_model_direction"],
            json.dumps(updated_values["api_boundaries"]),
            updated_values["testing_strategy"],
            json.dumps(updated_values["deployment_assumptions"]),
            json.dumps(updated_values["security_assumptions"]),
            json.dumps(updated_values["observability_assumptions"]),
            json.dumps(updated_values["integration_list"]),
            now(),
            update.package_id,
        ),
    )
    changed_fields = [field for field in values if updated_values[field] != values[field]]
    record_event(
        conn,
        config,
        actor=actor,
        event_type="architecture_package.updated",
        target_type="architecture_package",
        target_id=update.package_id,
        metadata={"changed_fields": changed_fields},
    )
    return True


def approve_architecture_package(
    conn: sqlite3.Connection,
    config: Config,
    package_id: str,
    *,
    actor: str = "operator",
    reason: str | None = None,
) -> bool:
    package = get_architecture_package(conn, package_id)
    _require_approved_requirements(conn, package["project_id"])
    _require_architecture_decision(conn, package["project_id"])
    _require_engineering_lead_review(conn, package_id)
    if package["status"] == "approved":
        return False
    timestamp = now()
    conn.execute(
        """
        UPDATE architecture_packages
        SET status = 'approved', approved_by = ?, approved_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (actor, timestamp, timestamp, package_id),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="architecture_package.approved",
        target_type="architecture_package",
        target_id=package_id,
        metadata={"project_id": package["project_id"], "from": package["status"], "to": "approved"},
    )
    create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="architecture_package",
            target_id=package_id,
            project_id=package["project_id"],
            decision="approved",
            actor=actor,
            reason=reason,
            metadata={
                "previous_status": package["status"],
                "new_status": "approved",
                "requirements_history_id": package["requirements_history_id"],
            },
        ),
    )
    return True


def invalidate_approved_architecture_packages(
    conn: sqlite3.Connection,
    config: Config,
    project_id: str,
    *,
    actor: str = "operator",
    reason: str = "approved requirements changed",
) -> list[str]:
    packages = list(
        conn.execute(
            """
            SELECT id, status FROM architecture_packages
            WHERE project_id = ? AND status = 'approved'
            ORDER BY created_at
            """,
            (project_id,),
        ).fetchall()
    )
    if not packages:
        return []
    timestamp = now()
    package_ids = [package["id"] for package in packages]
    conn.executemany(
        """
        UPDATE architecture_packages
        SET status = 'changes_requested',
            approved_by = NULL,
            approved_at = NULL,
            updated_at = ?
        WHERE id = ?
        """,
        [(timestamp, package_id) for package_id in package_ids],
    )
    for package in packages:
        record_event(
            conn,
            config,
            actor=actor,
            event_type="architecture_package.invalidated",
            target_type="architecture_package",
            target_id=package["id"],
            metadata={
                "project_id": project_id,
                "from": package["status"],
                "to": "changes_requested",
                "reason": reason,
            },
        )
    return package_ids


def create_architecture_decision(
    conn: sqlite3.Connection,
    config: Config,
    decision: ArchitectureDecisionCreate,
    *,
    actor: str = "operator",
) -> str:
    decision.validate()
    _require_project(conn, decision.project_id)
    if decision.status not in ARCHITECTURE_DECISION_STATUSES:
        raise ValueError(f"invalid architecture decision status: {decision.status}")
    decision_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO architecture_decisions
            (id, project_id, title, context, decision, consequences, alternatives_considered,
             status, owner, created_at, supersedes)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            decision_id,
            decision.project_id,
            decision.title,
            decision.context,
            decision.decision,
            decision.consequences,
            json.dumps(decision.alternatives_considered),
            decision.status,
            decision.owner,
            now(),
            decision.supersedes,
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="architecture_decision.created",
        target_type="architecture_decision",
        target_id=decision_id,
        metadata={"project_id": decision.project_id, "status": decision.status},
    )
    return decision_id


def get_architecture_decision(conn: sqlite3.Connection, decision_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM architecture_decisions WHERE id = ?", (decision_id,)).fetchone()
    if row is None:
        raise ValueError(f"architecture decision not found: {decision_id}")
    return row


def list_architecture_decisions(conn: sqlite3.Connection, project_id: str | None = None) -> list[sqlite3.Row]:
    if project_id is None:
        return list(conn.execute("SELECT * FROM architecture_decisions ORDER BY created_at DESC").fetchall())
    return list(
        conn.execute(
            "SELECT * FROM architecture_decisions WHERE project_id = ? ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()
    )


def update_architecture_decision_status(
    conn: sqlite3.Connection,
    config: Config,
    decision_id: str,
    status: str,
    *,
    actor: str = "operator",
) -> bool:
    if status not in ARCHITECTURE_DECISION_STATUSES:
        raise ValueError(f"invalid architecture decision status: {status}")
    current = get_architecture_decision(conn, decision_id)
    if current["status"] == status:
        return False
    conn.execute("UPDATE architecture_decisions SET status = ? WHERE id = ?", (status, decision_id))
    record_event(
        conn,
        config,
        actor=actor,
        event_type="architecture_decision.status_updated",
        target_type="architecture_decision",
        target_id=decision_id,
        metadata={"from": current["status"], "to": status},
    )
    return True


def _require_approved_requirements(conn: sqlite3.Connection, project_id: str) -> None:
    row = conn.execute("SELECT approval_status FROM requirements WHERE project_id = ?", (project_id,)).fetchone()
    if row is None:
        raise ValueError("architecture package requires approved requirements")
    if row["approval_status"] != "approved":
        raise ValueError("architecture package requires approved requirements")


def _require_architecture_decision(conn: sqlite3.Connection, project_id: str) -> None:
    row = conn.execute(
        """
        SELECT id FROM architecture_decisions
        WHERE project_id = ? AND status IN ('proposed', 'approved')
        LIMIT 1
        """,
        (project_id,),
    ).fetchone()
    if row is None:
        raise ValueError("architecture approval requires at least one proposed or approved ADR")


def _require_engineering_lead_review(conn: sqlite3.Connection, package_id: str) -> None:
    row = conn.execute(
        """
        SELECT id FROM architecture_reviews
        WHERE architecture_package_id = ?
          AND (reviewer_role = 'engineering_lead' OR reviewer_role = 'engineering-lead')
        LIMIT 1
        """,
        (package_id,),
    ).fetchone()
    if row is None:
        raise ValueError("architecture approval requires engineering-lead review")


def _require_project(conn: sqlite3.Connection, project_id: str) -> None:
    if conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone() is None:
        raise ValueError(f"project not found: {project_id}")


def _latest_requirements_history_id(conn: sqlite3.Connection, project_id: str) -> str | None:
    row = conn.execute(
        "SELECT id FROM requirements_history WHERE project_id = ? ORDER BY created_at DESC LIMIT 1",
        (project_id,),
    ).fetchone()
    return None if row is None else row["id"]
