from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.control.models import CapabilityCheckReportCreate
from .storage.repositories import capability_reports as capability_report_repo
from ..worker.storage.repositories.workers import get_sprint_plan


def create_capability_check_report(
    conn: DatabaseConnection,
    config: Config,
    report: CapabilityCheckReportCreate,
    *,
    actor: str = "operator",
) -> str:
    report.validate()
    plan = _require_sprint_plan(conn, report.sprint_plan_id)
    required = _required_capabilities_for_plan(conn, report.sprint_plan_id)
    available = _available_capabilities(conn, plan["project_id"], required)
    waived = sorted(set(report.waived_capabilities) & (required - available))
    missing = sorted(required - available - set(waived))
    available_list = sorted(available)
    ready = not missing
    report_id = str(uuid.uuid4())
    capability_report_repo.insert_capability_check_report(
        conn,
        report_id=report_id,
        sprint_plan_id=report.sprint_plan_id,
        project_id=plan["project_id"],
        available_capabilities_json=json.dumps(available_list),
        missing_capabilities_json=json.dumps(missing),
        waived_capabilities_json=json.dumps(waived),
        ready=ready,
        created_at=now(),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="capability_check_report.created",
        target_type="capability_check_report",
        target_id=report_id,
        metadata={
            "sprint_plan_id": report.sprint_plan_id,
            "project_id": plan["project_id"],
            "ready": ready,
            "missing_capabilities": missing,
            "waived_capabilities": waived,
        },
    )
    return report_id


def get_capability_check_report(conn: DatabaseConnection, report_id: str) -> sqlite3.Row:
    row = capability_report_repo.get_capability_check_report(conn, report_id)
    if row is None:
        raise ValueError(f"capability check report not found: {report_id}")
    return row


def list_capability_check_reports(
    conn: DatabaseConnection,
    *,
    sprint_plan_id: str | None = None,
    project_id: str | None = None,
) -> list[sqlite3.Row]:
    clauses: list[str] = []
    params: list[str] = []
    if sprint_plan_id is not None:
        clauses.append("sprint_plan_id = ?")
        params.append(sprint_plan_id)
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    return capability_report_repo.list_capability_check_reports(conn, clauses=clauses, params=params)


def _require_sprint_plan(conn: DatabaseConnection, sprint_plan_id: str) -> sqlite3.Row:
    row = get_sprint_plan(conn, sprint_plan_id)
    if row is None:
        raise ValueError(f"sprint plan not found: {sprint_plan_id}")
    return row


def _required_capabilities_for_plan(conn: DatabaseConnection, sprint_plan_id: str) -> set[str]:
    rows = capability_report_repo.list_required_capabilities_for_plan(conn, sprint_plan_id)
    required: set[str] = set()
    for row in rows:
        required.update(json.loads(row["required_capabilities"]))
    return required


def _available_capabilities(conn: DatabaseConnection, project_id: str, required: set[str]) -> set[str]:
    rows = capability_report_repo.list_available_capabilities(conn, project_id=project_id, required=required)
    return {row["name"] for row in rows}
