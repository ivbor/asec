from __future__ import annotations

import json
import sqlite3
from typing import Any

from .architecture import invalidate_approved_architecture_packages
from .artifacts import now
from .approvals import create_approval
from .audit import record_event
from .config import Config
from .models import ApprovalCreate, RequirementsUpdate
from .requirements_history import record_requirements_history


REQUIREMENT_FIELDS = [
    "target_users",
    "core_workflows",
    "data_model_expectations",
    "integrations",
    "acceptance_criteria",
    "non_functional_requirements",
    "assumptions",
]

LIST_FIELDS = [
    "target_users",
    "core_workflows",
    "data_model_expectations",
    "integrations",
    "confirmed_requirements",
    "assumptions",
    "open_questions",
    "acceptance_criteria",
    "non_functional_requirements",
    "out_of_scope",
]


def ensure_requirements(conn: sqlite3.Connection, project_id: str) -> None:
    _ensure_project(conn, project_id)
    conn.execute(
        """
        INSERT OR IGNORE INTO requirements (project_id)
        VALUES (?)
        """,
        (project_id,),
    )


def update_requirements(
    conn: sqlite3.Connection,
    config: Config,
    update: RequirementsUpdate,
    *,
    actor: str = "operator",
) -> None:
    update.validate()
    ensure_requirements(conn, update.project_id)
    current = get_requirements(conn, update.project_id)
    before_values = {field: _json_list(current[field]) for field in LIST_FIELDS}
    values = {field: list(before_values[field]) for field in LIST_FIELDS}
    for field in LIST_FIELDS:
        incoming = getattr(update, field)
        if incoming:
            values[field] = _dedupe([*values[field], *incoming])
    changed_fields = [field for field in LIST_FIELDS if values[field] != before_values[field]]
    approval_before = current["approval_status"]
    approval_after = "pending" if approval_before == "approved" and changed_fields else approval_before
    if not changed_fields and approval_before == approval_after:
        return
    conn.execute(
        """
        UPDATE requirements SET
            target_users = ?,
            core_workflows = ?,
            data_model_expectations = ?,
            integrations = ?,
            confirmed_requirements = ?,
            assumptions = ?,
            open_questions = ?,
            acceptance_criteria = ?,
            non_functional_requirements = ?,
            out_of_scope = ?,
            summary = ?,
            approval_status = CASE WHEN approval_status = 'approved' THEN 'pending' ELSE approval_status END,
            approved_by = CASE WHEN approval_status = 'approved' THEN NULL ELSE approved_by END,
            approved_at = CASE WHEN approval_status = 'approved' THEN NULL ELSE approved_at END
        WHERE project_id = ?
        """,
        (
            json.dumps(values["target_users"]),
            json.dumps(values["core_workflows"]),
            json.dumps(values["data_model_expectations"]),
            json.dumps(values["integrations"]),
            json.dumps(values["confirmed_requirements"]),
            json.dumps(values["assumptions"]),
            json.dumps(values["open_questions"]),
            json.dumps(values["acceptance_criteria"]),
            json.dumps(values["non_functional_requirements"]),
            json.dumps(values["out_of_scope"]),
            summarize_values(values),
            update.project_id,
        ),
    )
    record_requirements_history(
        conn,
        config,
        project_id=update.project_id,
        change_type="update",
        actor=actor,
        changed_fields=changed_fields,
        before_values={field: before_values[field] for field in changed_fields},
        after_values={field: values[field] for field in changed_fields},
        approval_status_before=approval_before,
        approval_status_after=approval_after,
        reason="requirements updated",
    )
    if approval_before == "approved" and changed_fields:
        invalidate_approved_architecture_packages(
            conn,
            config,
            update.project_id,
            actor=actor,
        )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="requirements.updated",
        target_type="requirements",
        target_id=update.project_id,
        metadata={"updated_fields": changed_fields},
    )


def get_requirements(conn: sqlite3.Connection, project_id: str) -> sqlite3.Row:
    ensure_requirements(conn, project_id)
    row = conn.execute("SELECT * FROM requirements WHERE project_id = ?", (project_id,)).fetchone()
    if row is None:
        raise ValueError(f"requirements not found for project: {project_id}")
    return row


def check_completeness(conn: sqlite3.Connection, project_id: str) -> dict[str, Any]:
    row = get_requirements(conn, project_id)
    missing = [field for field in REQUIREMENT_FIELDS if not _json_list(row[field])]
    return {
        "complete": not missing,
        "missing": missing,
        "approval_status": row["approval_status"],
    }


def summarize_requirements(conn: sqlite3.Connection, config: Config, project_id: str, *, actor: str = "operator") -> str:
    row = get_requirements(conn, project_id)
    values = {field: _json_list(row[field]) for field in LIST_FIELDS}
    summary = summarize_values(values)
    conn.execute("UPDATE requirements SET summary = ? WHERE project_id = ?", (summary, project_id))
    record_event(
        conn,
        config,
        actor=actor,
        event_type="requirements.summarized",
        target_type="requirements",
        target_id=project_id,
        metadata={"complete": check_completeness(conn, project_id)["complete"]},
    )
    return summary


def approve_requirements(conn: sqlite3.Connection, config: Config, project_id: str, *, actor: str = "operator") -> None:
    status = check_completeness(conn, project_id)
    if not status["complete"]:
        raise ValueError(f"requirements are incomplete: {', '.join(status['missing'])}")
    before = get_requirements(conn, project_id)
    conn.execute(
        """
        UPDATE requirements
        SET approval_status = 'approved', approved_by = ?, approved_at = ?, rejected_by = NULL, rejected_at = NULL
        WHERE project_id = ?
        """,
        (actor, now(), project_id),
    )
    record_requirements_history(
        conn,
        config,
        project_id=project_id,
        change_type="approve",
        actor=actor,
        changed_fields=[],
        before_values={},
        after_values={},
        approval_status_before=before["approval_status"],
        approval_status_after="approved",
        reason="requirements completeness gate passed",
    )
    create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="requirements",
            target_id=project_id,
            project_id=project_id,
            decision="approved",
            actor=actor,
            reason="requirements completeness gate passed",
            metadata={"complete": True},
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="requirements.approved",
        target_type="requirements",
        target_id=project_id,
        metadata={},
    )


def reject_requirements(conn: sqlite3.Connection, config: Config, project_id: str, *, actor: str = "operator") -> None:
    ensure_requirements(conn, project_id)
    before = get_requirements(conn, project_id)
    conn.execute(
        """
        UPDATE requirements
        SET approval_status = 'rejected', rejected_by = ?, rejected_at = ?, approved_by = NULL, approved_at = NULL
        WHERE project_id = ?
        """,
        (actor, now(), project_id),
    )
    record_requirements_history(
        conn,
        config,
        project_id=project_id,
        change_type="reject",
        actor=actor,
        changed_fields=[],
        before_values={},
        after_values={},
        approval_status_before=before["approval_status"],
        approval_status_after="rejected",
        reason="requirements rejected by operator",
    )
    create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="requirements",
            target_id=project_id,
            project_id=project_id,
            decision="rejected",
            actor=actor,
            reason="requirements rejected by operator",
            metadata={},
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="requirements.rejected",
        target_type="requirements",
        target_id=project_id,
        metadata={},
    )


def summarize_values(values: dict[str, list[str]]) -> str:
    sections = []
    labels = {
        "target_users": "Target users",
        "core_workflows": "Core workflows",
        "data_model_expectations": "Data model expectations",
        "integrations": "Integrations",
        "confirmed_requirements": "Confirmed requirements",
        "assumptions": "Assumptions",
        "open_questions": "Open questions",
        "acceptance_criteria": "Acceptance criteria",
        "non_functional_requirements": "Non-functional requirements",
        "out_of_scope": "Out of scope",
    }
    for field in LIST_FIELDS:
        items = values.get(field, [])
        if items:
            sections.append(f"{labels[field]}:\n" + "\n".join(f"- {item}" for item in items))
    return "\n\n".join(sections)


def _ensure_project(conn: sqlite3.Connection, project_id: str) -> None:
    if conn.execute("SELECT id FROM projects WHERE id = ?", (project_id,)).fetchone() is None:
        raise ValueError(f"project not found: {project_id}")


def _json_list(value: str | None) -> list[str]:
    if not value:
        return []
    parsed = json.loads(value)
    if not isinstance(parsed, list):
        return []
    return [str(item) for item in parsed]


def _dedupe(values: list[str]) -> list[str]:
    seen = set()
    result = []
    for value in values:
        normalized = value.strip()
        if normalized and normalized not in seen:
            seen.add(normalized)
            result.append(normalized)
    return result
