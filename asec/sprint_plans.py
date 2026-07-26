from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .approvals import create_approval
from .artifacts import now
from .audit import record_event
from .config import Config
from .models import ApprovalCreate, SprintPlanCreate
from .sprint_planning import require_sprint_planning_ready


def create_sprint_plan(
    conn: sqlite3.Connection,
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
    conn.execute(
        """
        INSERT INTO sprint_plans
            (id, project_id, architecture_package_id, architecture_revision_id, number,
             goal, status, task_candidate_ids, capacity_budget, token_budget,
             approved_by, approved_at, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            plan_id,
            plan.project_id,
            plan.architecture_package_id,
            plan.architecture_revision_id,
            plan.number,
            plan.goal,
            "draft",
            json.dumps(plan.task_candidate_ids),
            plan.capacity_budget,
            plan.token_budget,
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


def get_sprint_plan(conn: sqlite3.Connection, plan_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM sprint_plans WHERE id = ?", (plan_id,)).fetchone()
    if row is None:
        raise ValueError(f"sprint plan not found: {plan_id}")
    return row


def list_sprint_plans(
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
            f"SELECT * FROM sprint_plans {where} ORDER BY project_id, number",
            params,
        ).fetchall()
    )


def validate_sprint_approval_readiness(conn: sqlite3.Connection, plan_id: str) -> dict[str, Any]:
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
    return {
        "sprint_plan_id": plan_id,
        "project_id": plan["project_id"],
        "task_candidate_ids": [candidate["id"] for candidate in candidates],
        "capability_report_id": report["id"],
        "capability_report_ready": bool(report["ready"]),
        "warnings": warnings,
    }


def approve_sprint_plan(
    conn: sqlite3.Connection,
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
    conn.execute(
        """
        UPDATE sprint_plans
        SET status = 'approved', approved_by = ?, approved_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (actor, timestamp, timestamp, plan_id),
    )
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
    conn: sqlite3.Connection,
    *,
    architecture_revision_id: str,
    architecture_package_id: str,
    project_id: str,
) -> sqlite3.Row:
    revision = conn.execute(
        """
        SELECT * FROM architecture_package_revisions
        WHERE id = ?
        """,
        (architecture_revision_id,),
    ).fetchone()
    if revision is None:
        raise ValueError(f"architecture package revision not found: {architecture_revision_id}")
    if revision["architecture_package_id"] != architecture_package_id:
        raise ValueError("sprint plan architecture revision must match architecture package")
    if revision["project_id"] != project_id:
        raise ValueError("sprint plan architecture revision must match project")
    return revision


def _task_candidates_for_plan(conn: sqlite3.Connection, plan_id: str) -> list[sqlite3.Row]:
    return list(
        conn.execute(
            "SELECT * FROM sprint_task_candidates WHERE sprint_plan_id = ? ORDER BY created_at",
            (plan_id,),
        ).fetchall()
    )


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


def _latest_capability_report(conn: sqlite3.Connection, plan_id: str) -> sqlite3.Row | None:
    return conn.execute(
        """
        SELECT * FROM capability_check_reports
        WHERE sprint_plan_id = ?
        ORDER BY created_at DESC
        LIMIT 1
        """,
        (plan_id,),
    ).fetchone()
