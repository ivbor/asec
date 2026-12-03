from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..policies import reconciliation_policy_outcome
from ..runtime.config import Config
from .failure_triage import get_failure_report
from asec.planning.models import SprintTaskCandidateCreate
from ..planning.sprint_tasks import create_sprint_task_candidate
from .storage.repositories import reconciliation as reconciliation_repo
from ..control.storage.repositories.tasks import get_task
from ..worker.storage.repositories.workers import get_sprint_plan


def create_reconciliation_proposal_from_failure_report(
    conn: DatabaseConnection,
    config: Config,
    *,
    failure_report_id: str,
    sprint_plan_id: str,
    actor: str = "engineering_lead",
) -> str:
    report = get_failure_report(conn, failure_report_id)
    if report["recommended_action"] != "create_reconciliation_task":
        raise ValueError("reconciliation proposal requires create_reconciliation_task recommendation")
    plan = get_sprint_plan(conn, sprint_plan_id)
    if plan is None:
        raise ValueError(f"sprint plan not found: {sprint_plan_id}")
    if plan["project_id"] != report["project_id"]:
        raise ValueError("reconciliation sprint plan project must match failure report project")
    existing = reconciliation_repo.get_reconciliation_proposal_by_failure_report(conn, failure_report_id)
    if existing is not None:
        record_event(
            conn,
            config,
            actor=actor,
            event_type="reconciliation.proposal_reused",
            target_type="failure_report",
            target_id=failure_report_id,
            metadata={
                "project_id": report["project_id"],
                "task_id": report["task_id"],
                "worker_run_id": report["worker_run_id"],
                "merge_readiness_check_id": report["merge_readiness_check_id"],
                "sprint_plan_id": sprint_plan_id,
                "sprint_task_candidate_id": existing["sprint_task_candidate_id"],
                "failure_class": report["failure_class"],
                "policy_outcome": reconciliation_policy_outcome(
                    action="existing_proposal",
                    reason="reconciliation proposal already exists; retry after proposal promotion or rejection",
                ).to_dict(),
            },
        )
        return existing["sprint_task_candidate_id"]
    task = get_task(conn, report["task_id"])
    if task is None:
        raise ValueError(f"task not found: {report['task_id']}")
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        _candidate_from_failure_report(report, task, sprint_plan_id=sprint_plan_id),
        actor=actor,
    )
    reconciliation_repo.insert_reconciliation_proposal(
        conn,
        proposal_id=str(uuid.uuid4()),
        failure_report_id=failure_report_id,
        sprint_task_candidate_id=candidate_id,
        created_at=now(),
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
            "policy_outcome": reconciliation_policy_outcome(
                action="proposal_created",
                reason="reconciliation proposal created and awaits promotion",
            ).to_dict(),
        },
    )
    return candidate_id


def list_reconciliation_proposals(
    conn: DatabaseConnection,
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
    rows = reconciliation_repo.list_reconciliation_proposals(conn, clauses=clauses, params=params)
    return [
        {
            "id": row["id"],
            "failure_report_id": row["failure_report_id"],
            "sprint_task_candidate_id": row["sprint_task_candidate_id"],
            "created_at": row["created_at"],
            "policy_outcome": reconciliation_policy_outcome(
                action="proposal_created",
                reason="reconciliation proposal exists and awaits promotion",
            ).to_dict(),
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
    if not test_expectations:
        task_expectations = json.loads(task["test_expectations"])
        test_expectations = [item for item in task_expectations if isinstance(item, str) and item.strip()]
    if not test_expectations:
        # A reconciliation proposal must remain independently verifiable even
        # when its source task did not declare a verifier.
        test_expectations = ["python -m pytest"]
    dependencies = [f"source_failure_report:{report['id']}"]
    if report["worker_run_id"] is not None:
        dependencies.append(f"source_worker_run:{report['worker_run_id']}")
    return SprintTaskCandidateCreate(
        sprint_plan_id=sprint_plan_id,
        project_id=report["project_id"],
        title=f"Reconcile {report['failure_class']}: {report['summary'][:72]}",
        goal=(
            f"Resolve merge-readiness {report['failure_class']} for worker run "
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
    return []
