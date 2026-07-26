from __future__ import annotations

import json
import sqlite3
import uuid

from .artifacts import now
from .audit import record_event
from .config import Config
from .models import CapabilityCheckReportCreate


def create_capability_check_report(
    conn: sqlite3.Connection,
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
    conn.execute(
        """
        INSERT INTO capability_check_reports
            (id, sprint_plan_id, project_id, available_capabilities, missing_capabilities,
             waived_capabilities, ready, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            report_id,
            report.sprint_plan_id,
            plan["project_id"],
            json.dumps(available_list),
            json.dumps(missing),
            json.dumps(waived),
            int(ready),
            now(),
        ),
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


def get_capability_check_report(conn: sqlite3.Connection, report_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM capability_check_reports WHERE id = ?", (report_id,)).fetchone()
    if row is None:
        raise ValueError(f"capability check report not found: {report_id}")
    return row


def list_capability_check_reports(
    conn: sqlite3.Connection,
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
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(
        conn.execute(
            f"SELECT * FROM capability_check_reports {where} ORDER BY created_at",
            params,
        ).fetchall()
    )


def _require_sprint_plan(conn: sqlite3.Connection, sprint_plan_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM sprint_plans WHERE id = ?", (sprint_plan_id,)).fetchone()
    if row is None:
        raise ValueError(f"sprint plan not found: {sprint_plan_id}")
    return row


def _required_capabilities_for_plan(conn: sqlite3.Connection, sprint_plan_id: str) -> set[str]:
    rows = conn.execute(
        "SELECT required_capabilities FROM sprint_task_candidates WHERE sprint_plan_id = ?",
        (sprint_plan_id,),
    ).fetchall()
    required: set[str] = set()
    for row in rows:
        required.update(json.loads(row["required_capabilities"]))
    return required


def _available_capabilities(conn: sqlite3.Connection, project_id: str, required: set[str]) -> set[str]:
    if not required:
        return set()
    placeholders = ",".join("?" for _ in required)
    rows = conn.execute(
        f"""
        SELECT name FROM capabilities
        WHERE (project_id = ? OR project_id IS NULL)
          AND status = 'available'
          AND name IN ({placeholders})
        """,
        (project_id, *sorted(required)),
    ).fetchall()
    return {row["name"] for row in rows}
