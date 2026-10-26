from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import threading
import time
import uuid
from typing import Any

from ..control.approvals import create_approval
from ..monitoring.artifacts import now, write_artifact
from ..monitoring.audit import record_event
from ..policies import policy_kind
from ..review.code_audits import evaluate_code_audit_trigger
from ..runtime.config import Config
from ..runtime.constants import WORKER_RUN_STATUSES
from asec.control.models import ApprovalCreate
from ..control.states import transition_task, validate_task_tool_execution_readiness
from .storage.repositories import workers as worker_repo
from .models import WorkerDecisionCreate, WorkerResultCreate, WorkerRunCreate
from .worker_followups import (
    create_follow_up_task_candidate_from_worker_blocker,
    create_follow_up_task_candidates_from_worker_review,
)
from .worker_reviews import create_worker_review, list_worker_reviews, worker_review_for_run
from .worker_views import worker_run_dict


_WORKER_RUN_ATTEMPT_INSERT_LOCK = threading.Lock()


def create_worker_run(
    conn: DatabaseConnection,
    config: Config,
    worker_run: WorkerRunCreate,
    *,
    actor: str = "operator",
) -> str:
    worker_run.validate()
    is_internal_run = _is_internal_worker_run(worker_run.metadata)
    allowed_statuses = {"ready", "running", "needs_review", "changes_requested"} if is_internal_run else None
    readiness = validate_task_tool_execution_readiness(conn, worker_run.task_id, allowed_statuses=allowed_statuses)
    task = worker_repo.get_task(
        conn,
        worker_run.task_id,
        for_update=config.database.active_backend == "postgresql",
    )
    if task is None:
        raise ValueError(f"task not found: {worker_run.task_id}")
    if not task["context_bundle_id"]:
        raise ValueError("worker run requires assembled code intelligence context bundle")
    run_id = str(uuid.uuid4())
    timestamp = now()
    plan_ref = _write_plan_artifact(
        conn,
        config,
        worker_run.plan,
        created_by=actor,
        project_id=task["project_id"],
        task_id=worker_run.task_id,
    )
    attempt_number = _insert_worker_run_with_attempt_retry(
        conn,
        run_id=run_id,
        worker_run=worker_run,
        project_id=task["project_id"],
        context_bundle_id=task["context_bundle_id"],
        plan_ref=plan_ref,
        timestamp=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_run.created",
        target_type="worker_run",
        target_id=run_id,
        metadata={
            "task_id": worker_run.task_id,
            "project_id": task["project_id"],
            "context_bundle_id": task["context_bundle_id"],
            "attempt_number": attempt_number,
            "readiness": readiness,
        },
    )
    current_task = worker_repo.get_task_status(conn, worker_run.task_id)
    if current_task is not None and current_task["status"] == "ready":
        transition_task(conn, config, task_id=worker_run.task_id, new_status="running", actor=actor)
    return run_id


def get_worker_run(conn: DatabaseConnection, worker_run_id: str) -> dict[str, Any]:
    row = worker_repo.get_worker_run(conn, worker_run_id)
    if row is None:
        raise ValueError(f"worker run not found: {worker_run_id}")
    return worker_run_dict(row)


def list_worker_runs(
    conn: DatabaseConnection,
    *,
    task_id: str | None = None,
    project_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None and status not in WORKER_RUN_STATUSES:
        raise ValueError(f"invalid worker run status: {status}")
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [
        ("task_id", task_id),
        ("project_id", project_id),
        ("status", status),
    ]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    rows = worker_repo.list_worker_runs(conn, clauses=clauses, params=params)
    return [worker_run_dict(row) for row in rows]


def submit_worker_result(
    conn: DatabaseConnection,
    config: Config,
    result: WorkerResultCreate,
    *,
    actor: str = "worker",
) -> str:
    result.validate()
    row = worker_repo.get_worker_run(conn, result.worker_run_id)
    if row is None:
        raise ValueError(f"worker run not found: {result.worker_run_id}")
    if row["result_ref"] is not None:
        raise ValueError("worker result has already been submitted")
    if row["status"] in {"accepted", "changes_requested", "rejected"}:
        raise ValueError(f"worker result cannot be submitted from terminal status: {row['status']}")
    _require_tool_requests_for_run(conn, row, result.tool_request_ids)
    timestamp = now()
    payload = {
        "worker_run_id": result.worker_run_id,
        "task_id": row["task_id"],
        "project_id": row["project_id"],
        "context_bundle_id": row["context_bundle_id"],
        "changed_files": result.changed_files,
        "diff_ref": None,
        "tool_request_ids": result.tool_request_ids,
        "tests_run": result.tests_run,
        "test_status": result.test_status,
        "failures": result.failures,
        "failure_records": result.failure_records,
        "acceptance_criteria_coverage": result.acceptance_criteria_coverage,
        "validation_obligations": result.validation_obligations,
        "deliverables": result.deliverables,
        "path_expansion_requests": result.path_expansion_requests,
        "notes": result.notes,
        "blocker_report": result.blocker_report,
        "structured_report": result.structured_report,
        "metadata": result.metadata,
        "submitted_at": timestamp,
    }
    diff_ref = None
    if result.diff:
        diff_ref = write_artifact(
            conn,
            config,
            "diff",
            result.diff,
            created_by=actor,
            project_id=row["project_id"],
            task_id=row["task_id"],
            suffix=".diff",
        )
        payload["diff_ref"] = diff_ref
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        payload,
        created_by=actor,
        project_id=row["project_id"],
        task_id=row["task_id"],
    )
    worker_repo.submit_worker_result(
        conn,
        worker_run_id=result.worker_run_id,
        result_ref=result_ref,
        tool_request_ids_json=json.dumps(result.tool_request_ids),
        submitted_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_result.submitted",
        target_type="worker_run",
        target_id=result.worker_run_id,
        metadata={
            "task_id": row["task_id"],
            "project_id": row["project_id"],
            "result_ref": result_ref,
            "changed_file_count": len(result.changed_files),
            "tool_request_count": len(result.tool_request_ids),
            "test_status": result.test_status,
            "failure_count": len(result.failures),
            "failure_record_count": len(result.failure_records),
            "has_blocker_report": result.blocker_report is not None,
            "has_structured_report": bool(result.structured_report),
        },
    )
    metadata = json.loads(row["metadata"])
    task = worker_repo.get_task_status(conn, row["task_id"])
    if (
        task is not None
        and task["status"] == "running"
        and not _worker_team_has_remaining_tasks(conn, metadata)
        # A worker-team result is only slice evidence.  The team rollup owns
        # the parent transition after it has reconciled every slice lineage;
        # otherwise a reviewable last retry can advance the parent before the
        # team records a failed sibling or contract gap.
        and not _is_worker_team_internal_run(metadata)
    ):
        transition_task(conn, config, task_id=row["task_id"], new_status="needs_review", actor=actor)
    return result_ref


def decide_worker_run(
    conn: DatabaseConnection,
    config: Config,
    decision: WorkerDecisionCreate,
) -> str:
    decision.validate()
    worker_run = worker_repo.get_worker_run(conn, decision.worker_run_id)
    if worker_run is None:
        raise ValueError(f"worker run not found: {decision.worker_run_id}")
    if worker_run["status"] != "reviewed":
        raise ValueError("operator decision requires worker run status reviewed")
    review = worker_review_for_run(conn, decision.worker_run_id)
    if review is None:
        raise ValueError("operator decision requires engineering-lead worker review")
    review_policy_kind = policy_kind(review.get("policy_outcome"))
    if decision.decision == "accept" and review_policy_kind != "accept":
        raise ValueError("operator acceptance requires an accept worker review policy outcome")
    approval_decision = "approved" if decision.decision == "accept" else "rejected"
    approval_id = create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="worker_run",
            target_id=decision.worker_run_id,
            project_id=worker_run["project_id"],
            task_id=worker_run["task_id"],
            decision=approval_decision,
            actor=decision.actor,
            reason=decision.reason,
            metadata={
                "worker_decision": decision.decision,
                "worker_run_status_before": worker_run["status"],
                "review_id": review["review_id"],
                "review_verdict": review["verdict"],
                "review_policy_outcome": review["policy_outcome"],
            },
        ),
    )
    timestamp = now()
    status = {
        "accept": "accepted",
        "request_changes": "changes_requested",
        "reject": "rejected",
    }[decision.decision]
    worker_repo.decide_worker_run(conn, worker_run_id=decision.worker_run_id, status=status, completed_at=timestamp)
    metadata = json.loads(worker_run["metadata"])
    is_internal_run = _is_internal_worker_run(metadata)
    if not is_internal_run:
        task_status = {
            "accept": "merged",
            "request_changes": "changes_requested",
            "reject": "failed",
        }[decision.decision]
        transition_task(conn, config, task_id=worker_run["task_id"], new_status=task_status, actor=decision.actor)
    code_audit_trigger_id = None
    if decision.decision == "accept" and not is_internal_run:
        code_audit_trigger_id = evaluate_code_audit_trigger(
            conn,
            config,
            worker_run_id=decision.worker_run_id,
            actor=decision.actor,
        )
    record_event(
        conn,
        config,
        actor=decision.actor,
        event_type="worker_run.decided",
        target_type="worker_run",
        target_id=decision.worker_run_id,
        metadata={
            "task_id": worker_run["task_id"],
            "project_id": worker_run["project_id"],
            "decision": decision.decision,
            "approval_id": approval_id,
            "review_id": review["review_id"],
            "status": status,
            "code_audit_trigger_id": code_audit_trigger_id,
        },
    )
    return approval_id


def _is_internal_worker_run(metadata: dict[str, Any]) -> bool:
    return bool(
        metadata.get("worker_subloop_id")
        or (metadata.get("worker_team_id") and metadata.get("worker_team_task_id"))
    )


def _is_worker_team_internal_run(metadata: dict[str, Any]) -> bool:
    return bool(metadata.get("worker_team_id") and metadata.get("worker_team_task_id"))


def _worker_team_has_remaining_tasks(conn: DatabaseConnection, metadata: dict[str, Any]) -> bool:
    if not _is_worker_team_internal_run(metadata):
        return False
    worker_team_id = str(metadata.get("worker_team_id"))
    worker_team_task_id = str(metadata.get("worker_team_task_id"))
    rows = conn.execute(
        """
        SELECT id, status
        FROM worker_team_tasks
        WHERE worker_team_id = ?
        """,
        (worker_team_id,),
    ).fetchall()
    if not rows:
        return False
    return any(
        str(row["id"]) != worker_team_task_id and row["status"] in {"pending", "running"}
        for row in rows
    )


def _worker_result_is_reviewable(result: WorkerResultCreate) -> bool:
    if result.failures or result.failure_records:
        return False
    return str(result.test_status or "").lower() != "failed"


def _next_attempt_number(conn: DatabaseConnection, task_id: str) -> int:
    return worker_repo.next_attempt_number(conn, task_id)


def _insert_worker_run_with_attempt_retry(
    conn: DatabaseConnection,
    *,
    run_id: str,
    worker_run: WorkerRunCreate,
    project_id: str,
    context_bundle_id: str,
    plan_ref: str,
    timestamp: str,
) -> int:
    last_error: sqlite3.IntegrityError | None = None
    with _WORKER_RUN_ATTEMPT_INSERT_LOCK:
        for retry_index in range(5):
            attempt_number = _next_attempt_number(conn, worker_run.task_id)
            try:
                worker_repo.insert_worker_run(
                    conn,
                    run_id=run_id,
                    task_id=worker_run.task_id,
                    project_id=project_id,
                    context_bundle_id=context_bundle_id,
                    attempt_number=attempt_number,
                    plan_ref=plan_ref,
                    started_by=worker_run.started_by,
                    started_at=timestamp,
                    metadata_json=json.dumps(worker_run.metadata, sort_keys=True),
                )
                return attempt_number
            except sqlite3.IntegrityError as exc:
                if not worker_repo.is_worker_run_attempt_collision(exc):
                    raise
                last_error = exc
                time.sleep(0.01 * (retry_index + 1))
    assert last_error is not None
    raise last_error


def _write_plan_artifact(
    conn: DatabaseConnection,
    config: Config,
    plan: str | dict[str, Any] | list[Any] | None,
    *,
    created_by: str,
    project_id: str,
    task_id: str,
) -> str | None:
    if plan is None:
        return None
    return write_artifact(
        conn,
        config,
        "worker_plan",
        plan,
        created_by=created_by,
        project_id=project_id,
        task_id=task_id,
    )


def _require_tool_requests_for_run(
    conn: DatabaseConnection,
    worker_run: sqlite3.Row,
    tool_request_ids: list[str],
) -> None:
    if not tool_request_ids:
        return
    rows = worker_repo.list_tool_requests_by_ids(conn, tool_request_ids)
    found = {row["id"] for row in rows}
    missing = [tool_request_id for tool_request_id in tool_request_ids if tool_request_id not in found]
    if missing:
        raise ValueError(f"tool requests not found: {', '.join(missing)}")
    invalid = [
        row["id"]
        for row in rows
        if row["task_id"] != worker_run["task_id"] or row["project_id"] != worker_run["project_id"]
    ]
    if invalid:
        raise ValueError(f"tool requests do not belong to worker run task: {', '.join(invalid)}")
