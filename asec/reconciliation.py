from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .artifacts import now
from .audit import record_event
from .config import Config
from .failure_triage import get_failure_report
from .models import SprintTaskCandidateCreate
from .sprint_tasks import create_sprint_task_candidate


def create_reconciliation_proposal_from_failure_report(
    conn: sqlite3.Connection,
    config: Config,
    *,
    failure_report_id: str,
    sprint_plan_id: str,
    actor: str = "engineering_lead",
) -> str:
    report = get_failure_report(conn, failure_report_id)
    if report["recommended_action"] != "create_reconciliation_task":
        raise ValueError("reconciliation proposal requires create_reconciliation_task recommendation")
    plan = conn.execute("SELECT * FROM sprint_plans WHERE id = ?", (sprint_plan_id,)).fetchone()
    if plan is None:
        raise ValueError(f"sprint plan not found: {sprint_plan_id}")
    if plan["project_id"] != report["project_id"]:
        raise ValueError("reconciliation sprint plan project must match failure report project")
    existing = conn.execute(
        "SELECT sprint_task_candidate_id FROM reconciliation_proposals WHERE failure_report_id = ?",
        (failure_report_id,),
    ).fetchone()
    if existing is not None:
        return existing["sprint_task_candidate_id"]
    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (report["task_id"],)).fetchone()
    if task is None:
        raise ValueError(f"task not found: {report['task_id']}")
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        _candidate_from_failure_report(report, task, sprint_plan_id=sprint_plan_id),
        actor=actor,
    )
    conn.execute(
        """
        INSERT INTO reconciliation_proposals
            (id, failure_report_id, sprint_task_candidate_id, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (str(uuid.uuid4()), failure_report_id, candidate_id, now()),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="reconciliation.proposal_created",
        target_type="failure_report",
        target_id=failure_report_id,
        metadata={
            "project_id": report["project_id"],
            "task_id": report["task_id"],
            "worker_run_id": report["worker_run_id"],
            "merge_readiness_check_id": report["merge_readiness_check_id"],
            "sprint_plan_id": sprint_plan_id,
            "sprint_task_candidate_id": candidate_id,
            "failure_class": report["failure_class"],
        },
    )
    return candidate_id


def list_reconciliation_proposals(
    conn: sqlite3.Connection,
    *,
    failure_report_id: str | None = None,
    sprint_task_candidate_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [
        ("failure_report_id", failure_report_id),
        ("sprint_task_candidate_id", sprint_task_candidate_id),
    ]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM reconciliation_proposals {where} ORDER BY created_at",
        params,
    ).fetchall()
    return [
        {
            "id": row["id"],
            "failure_report_id": row["failure_report_id"],
            "sprint_task_candidate_id": row["sprint_task_candidate_id"],
            "created_at": row["created_at"],
        }
        for row in rows
    ]


def _candidate_from_failure_report(
    report: dict[str, Any],
    task: sqlite3.Row,
    *,
    sprint_plan_id: str,
) -> SprintTaskCandidateCreate:
    metadata = report["metadata"]
    conflict_paths = metadata.get("conflict_paths", [])
    owned_paths = conflict_paths if conflict_paths else _paths_from_metadata(metadata)
    if not owned_paths:
        owned_paths = ["."]
    test_expectations = _test_expectations_from_metadata(metadata)
    dependencies = [f"source_failure_report:{report['id']}"]
    if report["worker_run_id"] is not None:
        dependencies.append(f"source_worker_run:{report['worker_run_id']}")
    return SprintTaskCandidateCreate(
        sprint_plan_id=sprint_plan_id,
        project_id=report["project_id"],
        title=f"Reconcile {report['failure_class']}: {report['summary'][:72]}",
        goal=(
            f"Resolve Phase 7 {report['failure_class']} for worker run "
            f"{report['worker_run_id']}: {report['summary']}"
        ),
        owner_role=task["owner_role"],
        owned_paths=owned_paths,
        acceptance_criteria=[
            f"failure report {report['id']} is resolved",
            "merge readiness can be rechecked without this failure recurring",
        ],
        test_expectations=test_expectations,
        dependencies=dependencies,
        required_capabilities=[],
        risk_notes=[
            f"source:failure_report:{report['id']}",
            f"source:merge_readiness_check:{report['merge_readiness_check_id']}",
            f"failure_class:{report['failure_class']}",
            "proposal_only:not_active_task",
        ],
    )


def _paths_from_metadata(metadata: dict[str, Any]) -> list[str]:
    ownership_review = metadata.get("ownership_review", {})
    changed_files = ownership_review.get("changed_files", [])
    return [path for path in changed_files if isinstance(path, str) and path.strip()]


def _test_expectations_from_metadata(metadata: dict[str, Any]) -> list[str]:
    required = metadata.get("required_test_evidence", [])
    if required:
        return [item for item in required if isinstance(item, str) and item.strip()]
    return ["re-run merge readiness check after reconciliation"]
