from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from ..control.approvals import create_approval
from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.control.models import ApprovalCreate
from asec.planning.models import SprintPlanCreate
from .storage.repositories import sprint_work as sprint_work_repo
from .sprint_planning import require_sprint_planning_ready
from .task_packaging import validate_split_task_fallback


def create_sprint_plan(
    conn: DatabaseConnection,
    config: Config,
    plan: SprintPlanCreate,
    *,
    actor: str = "operator",
) -> str:
    plan.validate()
    package = require_sprint_planning_ready(conn, plan.architecture_package_id)
    if package["project_id"] != plan.project_id:
        raise ValueError("sprint plan project must match architecture package project")
    _require_matching_architecture_revision(
        conn,
        architecture_revision_id=plan.architecture_revision_id,
        architecture_package_id=plan.architecture_package_id,
        project_id=plan.project_id,
    )
    plan_id = str(uuid.uuid4())
    timestamp = now()
    sprint_work_repo.insert_sprint_plan(
        conn,
        plan_id=plan_id,
        project_id=plan.project_id,
        architecture_package_id=plan.architecture_package_id,
        architecture_revision_id=plan.architecture_revision_id,
        number=plan.number,
        goal=plan.goal,
        status="draft",
        task_candidate_ids_json=json.dumps(plan.task_candidate_ids),
        capacity_budget=plan.capacity_budget,
        token_budget=plan.token_budget,
        approved_by=None,
        approved_at=None,
        created_at=timestamp,
        updated_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="sprint_plan.created",
        target_type="sprint_plan",
        target_id=plan_id,
        metadata={
            "project_id": plan.project_id,
            "architecture_package_id": plan.architecture_package_id,
            "architecture_revision_id": plan.architecture_revision_id,
            "number": plan.number,
            "status": "draft",
        },
    )
    return plan_id


def get_sprint_plan(conn: DatabaseConnection, plan_id: str) -> sqlite3.Row:
    row = sprint_work_repo.get_sprint_plan(conn, plan_id)
    if row is None:
        raise ValueError(f"sprint plan not found: {plan_id}")
    return row


def list_sprint_plans(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    architecture_package_id: str | None = None,
) -> list[sqlite3.Row]:
    return sprint_work_repo.list_sprint_plans(
        conn,
        project_id=project_id,
        architecture_package_id=architecture_package_id,
    )


def validate_sprint_approval_readiness(conn: DatabaseConnection, plan_id: str) -> dict[str, Any]:
    plan = get_sprint_plan(conn, plan_id)
    require_sprint_planning_ready(conn, plan["architecture_package_id"])
    _require_matching_architecture_revision(
        conn,
        architecture_revision_id=plan["architecture_revision_id"],
        architecture_package_id=plan["architecture_package_id"],
        project_id=plan["project_id"],
    )
    candidates = _task_candidates_for_plan(conn, plan_id)
    if not candidates:
        raise ValueError("sprint approval requires at least one task candidate")
    incomplete = _incomplete_task_candidates(candidates)
    if incomplete:
        raise ValueError(f"sprint approval requires complete task candidates: {', '.join(incomplete)}")
    report = _latest_capability_report(conn, plan_id)
    if report is None:
        raise ValueError("sprint approval requires a capability readiness report")
    missing_capabilities = json.loads(report["missing_capabilities"])
    waived_capabilities = json.loads(report["waived_capabilities"])
    warnings = []
    if missing_capabilities:
        warnings.append(
            {
                "type": "missing_capabilities",
                "message": "capability gaps require explicit waiver before task execution",
                "capabilities": missing_capabilities,
            }
        )
    if waived_capabilities:
        warnings.append(
            {
                "type": "waived_capabilities",
                "message": "waived capabilities must drive implementation work or alternative analysis",
                "capabilities": waived_capabilities,
            }
        )
    warnings.extend(_unresolved_dependency_warnings(candidates))
    consolidation_checks = _candidate_consolidation_checks(candidates)
    return {
        "sprint_plan_id": plan_id,
        "project_id": plan["project_id"],
        "task_candidate_ids": [candidate["id"] for candidate in candidates],
        "capability_report_id": report["id"],
        "capability_report_ready": bool(report["ready"]),
        "candidate_consolidation_checks": consolidation_checks,
        "warnings": warnings,
    }


def approve_sprint_plan(
    conn: DatabaseConnection,
    config: Config,
    plan_id: str,
    *,
    actor: str = "operator",
    reason: str | None = None,
) -> bool:
    plan = get_sprint_plan(conn, plan_id)
    if plan["status"] == "approved":
        return False
    readiness = validate_sprint_approval_readiness(conn, plan_id)
    timestamp = now()
    sprint_work_repo.mark_sprint_plan_approved(conn, plan_id=plan_id, approved_by=actor, approved_at=timestamp)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="sprint_plan.approved",
        target_type="sprint_plan",
        target_id=plan_id,
        metadata={
            "project_id": plan["project_id"],
            "from": plan["status"],
            "to": "approved",
            "capability_report_id": readiness["capability_report_id"],
            "warnings": readiness["warnings"],
        },
    )
    create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="sprint_plan",
            target_id=plan_id,
            project_id=plan["project_id"],
            decision="approved",
            actor=actor,
            reason=reason,
            metadata={
                "previous_status": plan["status"],
                "new_status": "approved",
                "architecture_package_id": plan["architecture_package_id"],
                "architecture_revision_id": plan["architecture_revision_id"],
                "task_candidate_ids": readiness["task_candidate_ids"],
                "capability_report_id": readiness["capability_report_id"],
                "capability_report_ready": readiness["capability_report_ready"],
                "warnings": readiness["warnings"],
            },
        ),
    )
    return True


def _require_matching_architecture_revision(
    conn: DatabaseConnection,
    *,
    architecture_revision_id: str,
    architecture_package_id: str,
    project_id: str,
) -> sqlite3.Row:
    revision = sprint_work_repo.get_architecture_package_revision(conn, architecture_revision_id)
    if revision is None:
        raise ValueError(f"architecture package revision not found: {architecture_revision_id}")
    if revision["architecture_package_id"] != architecture_package_id:
        raise ValueError("sprint plan architecture revision must match architecture package")
    if revision["project_id"] != project_id:
        raise ValueError("sprint plan architecture revision must match project")
    return revision


def _task_candidates_for_plan(conn: DatabaseConnection, plan_id: str) -> list[sqlite3.Row]:
    return sprint_work_repo.list_sprint_task_candidates_for_plan(conn, plan_id)


def _incomplete_task_candidates(candidates: list[sqlite3.Row]) -> list[str]:
    incomplete = []
    for candidate in candidates:
        if (
            not candidate["owner_role"].strip()
            or not json.loads(candidate["owned_paths"])
            or not json.loads(candidate["acceptance_criteria"])
            or not json.loads(candidate["test_expectations"])
        ):
            incomplete.append(candidate["id"])
    return incomplete


def _candidate_consolidation_checks(candidates: list[sqlite3.Row]) -> list[dict[str, Any]]:
    issues = validate_split_task_fallback(candidates)
    checks: list[dict[str, Any]] = []
    for issue in issues:
        left = candidates[issue.left_index]
        right = candidates[issue.right_index]
        checks.append(
            {
                "candidate_ids": [left["id"], right["id"]],
                "decision": issue.decision,
                "reasons": issue.reasons,
                "recommended_action": (
                    "consolidate_or_add_split_rationale" if issue.decision == "group" else "review_task_packaging"
                ),
            }
        )
    return checks


def _unresolved_dependency_warnings(candidates: list[sqlite3.Row]) -> list[dict[str, Any]]:
    candidate_titles = {candidate["title"] for candidate in candidates}
    warnings = []
    for candidate in candidates:
        unresolved = [
            dependency
            for dependency in json.loads(candidate["dependencies"])
            if not _is_executable_dependency_reference(dependency, candidate_titles)
        ]
        if unresolved:
            warnings.append(
                {
                    "type": "unresolved_candidate_dependencies",
                    "message": "candidate dependencies not matching earlier task titles are treated as risk notes, not executable blockers",
                    "candidate_id": candidate["id"],
                    "dependencies": unresolved,
                }
            )
    return warnings


def _is_executable_dependency_reference(dependency: Any, candidate_titles: set[str]) -> bool:
    if not isinstance(dependency, str):
        return False
    if dependency in candidate_titles:
        return True
    return dependency.startswith(("source_task:", "source:task:", "source_worker_run:", "source:worker_run:"))


def _latest_capability_report(conn: DatabaseConnection, plan_id: str) -> sqlite3.Row | None:
    return sprint_work_repo.get_latest_capability_report(conn, plan_id)
