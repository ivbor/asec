from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from .architecture import invalidate_approved_architecture_packages
from ..monitoring.artifacts import now
from ..control.approvals import create_approval
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.control.models import ApprovalCreate
from asec.planning.models import RequirementsUpdate
from .storage.repositories import requirements as requirements_repo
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


def ensure_requirements(conn: DatabaseConnection, project_id: str) -> None:
    _ensure_project(conn, project_id)
    if requirements_repo.requirements_exist(conn, project_id):
        return
    requirements_repo.insert_requirements(conn, project_id)


def update_requirements(
    conn: DatabaseConnection,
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
    requirements_repo.update_requirements_values(
        conn,
        project_id=update.project_id,
        target_users_json=json.dumps(values["target_users"]),
        core_workflows_json=json.dumps(values["core_workflows"]),
        data_model_expectations_json=json.dumps(values["data_model_expectations"]),
        integrations_json=json.dumps(values["integrations"]),
        confirmed_requirements_json=json.dumps(values["confirmed_requirements"]),
        assumptions_json=json.dumps(values["assumptions"]),
        open_questions_json=json.dumps(values["open_questions"]),
        acceptance_criteria_json=json.dumps(values["acceptance_criteria"]),
        non_functional_requirements_json=json.dumps(values["non_functional_requirements"]),
        out_of_scope_json=json.dumps(values["out_of_scope"]),
        summary=summarize_values(values),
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


def get_requirements(conn: DatabaseConnection, project_id: str) -> sqlite3.Row:
    ensure_requirements(conn, project_id)
    row = requirements_repo.get_requirements_for_project(conn, project_id)
    if row is None:
        raise ValueError(f"requirements not found for project: {project_id}")
    return row


def check_completeness(conn: DatabaseConnection, project_id: str) -> dict[str, Any]:
    row = get_requirements(conn, project_id)
    missing = [field for field in REQUIREMENT_FIELDS if not _json_list(row[field])]
    open_questions = _json_list(row["open_questions"])
    if open_questions:
        missing.append("open_questions")
    return {
        "complete": not missing,
        "missing": missing,
        "approval_status": row["approval_status"],
    }


def summarize_requirements(conn: DatabaseConnection, config: Config, project_id: str, *, actor: str = "operator") -> str:
    row = get_requirements(conn, project_id)
    values = {field: _json_list(row[field]) for field in LIST_FIELDS}
    summary = summarize_values(values)
    requirements_repo.update_requirements_summary(conn, project_id=project_id, summary=summary)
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


def approve_requirements(conn: DatabaseConnection, config: Config, project_id: str, *, actor: str = "operator") -> None:
    status = check_completeness(conn, project_id)
    if not status["complete"]:
        raise ValueError(f"requirements are incomplete: {', '.join(status['missing'])}")
    before = get_requirements(conn, project_id)
    requirements_repo.mark_requirements_approved(conn, project_id=project_id, approved_by=actor, approved_at=now())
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


def reject_requirements(conn: DatabaseConnection, config: Config, project_id: str, *, actor: str = "operator") -> None:
    ensure_requirements(conn, project_id)
    before = get_requirements(conn, project_id)
    requirements_repo.mark_requirements_rejected(conn, project_id=project_id, rejected_by=actor, rejected_at=now())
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


def _ensure_project(conn: DatabaseConnection, project_id: str) -> None:
    if not requirements_repo.project_exists(conn, project_id):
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
