from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid

from ..control.approvals import create_approval
from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from ..runtime.constants import ARCHITECTURE_DECISION_STATUSES
from asec.control.models import ApprovalCreate
from asec.planning.models import ArchitectureDecisionCreate, ArchitecturePackageCreate, ArchitecturePackageUpdate
from .storage.repositories import architecture as architecture_repo


def create_architecture_package(
    conn: DatabaseConnection,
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
    architecture_repo.insert_architecture_package(
        conn,
        package_id=package_id,
        project_id=package.project_id,
        requirements_history_id=requirements_history_id,
        status="draft",
        summary=package.summary,
        stack_direction=package.stack_direction,
        data_model_direction=package.data_model_direction,
        api_boundaries_json=json.dumps(package.api_boundaries),
        testing_strategy=package.testing_strategy,
        deployment_assumptions_json=json.dumps(package.deployment_assumptions),
        security_assumptions_json=json.dumps(package.security_assumptions),
        observability_assumptions_json=json.dumps(package.observability_assumptions),
        integration_list_json=json.dumps(package.integration_list),
        approved_by=None,
        approved_at=None,
        created_at=timestamp,
        updated_at=timestamp,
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


def get_architecture_package(conn: DatabaseConnection, package_id: str) -> sqlite3.Row:
    row = architecture_repo.get_architecture_package(conn, package_id)
    if row is None:
        raise ValueError(f"architecture package not found: {package_id}")
    return row


def list_architecture_packages(conn: DatabaseConnection, project_id: str | None = None) -> list[sqlite3.Row]:
    return architecture_repo.list_architecture_packages(conn, project_id)


def get_latest_architecture_package(conn: DatabaseConnection, project_id: str) -> sqlite3.Row | None:
    return architecture_repo.get_latest_architecture_package_for_project(conn, project_id)


def update_architecture_package(
    conn: DatabaseConnection,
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
    architecture_repo.update_architecture_package_values(
        conn,
        package_id=update.package_id,
        summary=updated_values["summary"],
        stack_direction=updated_values["stack_direction"],
        data_model_direction=updated_values["data_model_direction"],
        api_boundaries_json=json.dumps(updated_values["api_boundaries"]),
        testing_strategy=updated_values["testing_strategy"],
        deployment_assumptions_json=json.dumps(updated_values["deployment_assumptions"]),
        security_assumptions_json=json.dumps(updated_values["security_assumptions"]),
        observability_assumptions_json=json.dumps(updated_values["observability_assumptions"]),
        integration_list_json=json.dumps(updated_values["integration_list"]),
        updated_at=now(),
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
    conn: DatabaseConnection,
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
    architecture_repo.mark_architecture_package_approved(
        conn,
        package_id=package_id,
        approved_by=actor,
        approved_at=timestamp,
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


def request_architecture_revision(
    conn: DatabaseConnection,
    config: Config,
    package_id: str,
    *,
    actor: str = "operator",
    reason: str | None = None,
) -> bool:
    package = get_architecture_package(conn, package_id)
    _require_approved_requirements(conn, package["project_id"])
    if package["status"] == "changes_requested":
        return False
    architecture_repo.mark_architecture_package_changes_requested(
        conn,
        package_id=package_id,
        updated_at=now(),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="architecture_package.revision_requested",
        target_type="architecture_package",
        target_id=package_id,
        metadata={"project_id": package["project_id"], "reason": reason},
    )
    from asec.control.workflow_gates import resolve_workflow_gates_for_target

    resolve_workflow_gates_for_target(
        conn,
        config,
        target_type="architecture_package",
        target_id=package_id,
        resolved_by=actor,
        resolution="revision_requested",
    )
    return True


def invalidate_approved_architecture_packages(
    conn: DatabaseConnection,
    config: Config,
    project_id: str,
    *,
    actor: str = "operator",
    reason: str = "approved requirements changed",
) -> list[str]:
    packages = architecture_repo.list_approved_architecture_packages_for_project(conn, project_id)
    if not packages:
        return []
    timestamp = now()
    package_ids = [package["id"] for package in packages]
    architecture_repo.invalidate_architecture_packages(conn, package_ids=package_ids, updated_at=timestamp)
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
    conn: DatabaseConnection,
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
    architecture_repo.insert_architecture_decision(
        conn,
        decision_id=decision_id,
        project_id=decision.project_id,
        title=decision.title,
        context=decision.context,
        decision=decision.decision,
        consequences=decision.consequences,
        alternatives_considered_json=json.dumps(decision.alternatives_considered),
        status=decision.status,
        owner=decision.owner,
        created_at=now(),
        supersedes=decision.supersedes,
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


def get_architecture_decision(conn: DatabaseConnection, decision_id: str) -> sqlite3.Row:
    row = architecture_repo.get_architecture_decision(conn, decision_id)
    if row is None:
        raise ValueError(f"architecture decision not found: {decision_id}")
    return row


def list_architecture_decisions(conn: DatabaseConnection, project_id: str | None = None) -> list[sqlite3.Row]:
    return architecture_repo.list_architecture_decisions(conn, project_id)


def update_architecture_decision_status(
    conn: DatabaseConnection,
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
    architecture_repo.update_architecture_decision_status(conn, decision_id=decision_id, status=status)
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


def _require_approved_requirements(conn: DatabaseConnection, project_id: str) -> None:
    row = architecture_repo.get_requirements_approval_status(conn, project_id)
    if row is None:
        raise ValueError("architecture package requires approved requirements")
    if row["approval_status"] != "approved":
        raise ValueError("architecture package requires approved requirements")


def _require_architecture_decision(conn: DatabaseConnection, project_id: str) -> None:
    if not architecture_repo.has_approvable_architecture_decision(conn, project_id):
        raise ValueError("architecture approval requires at least one proposed or approved ADR")


def _require_engineering_lead_review(conn: DatabaseConnection, package_id: str) -> None:
    if not architecture_repo.has_engineering_lead_architecture_review(conn, package_id):
        raise ValueError("architecture approval requires engineering-lead review")


def _require_project(conn: DatabaseConnection, project_id: str) -> None:
    if not architecture_repo.project_exists(conn, project_id):
        raise ValueError(f"project not found: {project_id}")


def _latest_requirements_history_id(conn: DatabaseConnection, project_id: str) -> str | None:
    return architecture_repo.get_latest_requirements_history_id(conn, project_id)
