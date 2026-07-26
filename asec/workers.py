from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from .approvals import create_approval
from .artifacts import now, write_artifact
from .audit import record_event
from .code_audits import evaluate_code_audit_trigger
from .config import Config
from .constants import WORKER_RUN_STATUSES
from .models import ApprovalCreate, ReviewCreate, SprintTaskCandidateCreate, WorkerDecisionCreate, WorkerResultCreate
from .models import WorkerReviewCreate, WorkerRunCreate
from .reviews import create_review
from .sprint_tasks import create_sprint_task_candidate
from .states import transition_task, validate_task_tool_execution_readiness


def create_worker_run(
    conn: sqlite3.Connection,
    config: Config,
    worker_run: WorkerRunCreate,
    *,
    actor: str = "operator",
) -> str:
    worker_run.validate()
    readiness = validate_task_tool_execution_readiness(conn, worker_run.task_id)
    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (worker_run.task_id,)).fetchone()
    if task is None:
        raise ValueError(f"task not found: {worker_run.task_id}")
    if not task["context_bundle_id"]:
        raise ValueError("worker run requires assembled code intelligence context bundle")
    run_id = str(uuid.uuid4())
    timestamp = now()
    attempt_number = _next_attempt_number(conn, worker_run.task_id)
    plan_ref = _write_plan_artifact(
        conn,
        config,
        worker_run.plan,
        created_by=actor,
        project_id=task["project_id"],
        task_id=worker_run.task_id,
    )
    conn.execute(
        """
        INSERT INTO worker_runs
            (id, task_id, project_id, context_bundle_id, status, attempt_number,
             plan_ref, result_ref, tool_request_ids, model_invocation_ids,
             started_by, started_at, submitted_at, completed_at, metadata)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            run_id,
            worker_run.task_id,
            task["project_id"],
            task["context_bundle_id"],
            "created",
            attempt_number,
            plan_ref,
            None,
            "[]",
            "[]",
            worker_run.started_by,
            timestamp,
            None,
            None,
            json.dumps(worker_run.metadata, sort_keys=True),
        ),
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
    if task["status"] == "ready":
        transition_task(conn, config, task_id=worker_run.task_id, new_status="running", actor=actor)
    return run_id


def get_worker_run(conn: sqlite3.Connection, worker_run_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM worker_runs WHERE id = ?", (worker_run_id,)).fetchone()
    if row is None:
        raise ValueError(f"worker run not found: {worker_run_id}")
    return _worker_run_dict(row)


def list_worker_runs(
    conn: sqlite3.Connection,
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
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"SELECT * FROM worker_runs {where} ORDER BY started_at, attempt_number",
        params,
    ).fetchall()
    return [_worker_run_dict(row) for row in rows]


def submit_worker_result(
    conn: sqlite3.Connection,
    config: Config,
    result: WorkerResultCreate,
    *,
    actor: str = "worker",
) -> str:
    result.validate()
    row = conn.execute("SELECT * FROM worker_runs WHERE id = ?", (result.worker_run_id,)).fetchone()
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
        "tool_request_ids": result.tool_request_ids,
        "tests_run": result.tests_run,
        "test_status": result.test_status,
        "failures": result.failures,
        "acceptance_criteria_coverage": result.acceptance_criteria_coverage,
        "notes": result.notes,
        "submitted_at": timestamp,
    }
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        payload,
        created_by=actor,
        project_id=row["project_id"],
        task_id=row["task_id"],
    )
    conn.execute(
        """
        UPDATE worker_runs
        SET status = ?, result_ref = ?, tool_request_ids = ?, submitted_at = ?
        WHERE id = ?
        """,
        (
            "submitted_for_review",
            result_ref,
            json.dumps(result.tool_request_ids),
            timestamp,
            result.worker_run_id,
        ),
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
        },
    )
    task = conn.execute("SELECT status FROM tasks WHERE id = ?", (row["task_id"],)).fetchone()
    if task is not None and task["status"] == "running":
        transition_task(conn, config, task_id=row["task_id"], new_status="needs_review", actor=actor)
    return result_ref


def create_worker_review(
    conn: sqlite3.Connection,
    config: Config,
    review: WorkerReviewCreate,
    *,
    actor: str = "engineering_lead",
) -> str:
    review.validate()
    worker_run = conn.execute("SELECT * FROM worker_runs WHERE id = ?", (review.worker_run_id,)).fetchone()
    if worker_run is None:
        raise ValueError(f"worker run not found: {review.worker_run_id}")
    if worker_run["status"] != "submitted_for_review":
        raise ValueError("worker review requires worker run status submitted_for_review")
    existing = conn.execute(
        "SELECT id FROM worker_reviews WHERE worker_run_id = ?",
        (review.worker_run_id,),
    ).fetchone()
    if existing is not None:
        raise ValueError("worker run has already been reviewed")
    review_id = create_review(
        conn,
        ReviewCreate(
            task_id=worker_run["task_id"],
            reviewer_role=review.reviewer_role,
            verdict=review.verdict,
            findings=review.findings,
            required_changes=review.required_changes,
            tests_reviewed=review.tests_reviewed,
            architecture_alignment=review.architecture_alignment,
        ),
        config=config,
        actor=actor,
    )
    link_id = str(uuid.uuid4())
    timestamp = now()
    conn.execute(
        """
        INSERT INTO worker_reviews
            (id, worker_run_id, review_id, created_at)
        VALUES (?, ?, ?, ?)
        """,
        (link_id, review.worker_run_id, review_id, timestamp),
    )
    conn.execute(
        "UPDATE worker_runs SET status = ? WHERE id = ?",
        ("reviewed", review.worker_run_id),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_review.created",
        target_type="worker_run",
        target_id=review.worker_run_id,
        metadata={
            "task_id": worker_run["task_id"],
            "project_id": worker_run["project_id"],
            "review_id": review_id,
            "verdict": review.verdict,
            "reviewer_role": review.reviewer_role,
        },
    )
    return review_id


def list_worker_reviews(
    conn: sqlite3.Connection,
    *,
    worker_run_id: str | None = None,
    task_id: str | None = None,
) -> list[dict[str, Any]]:
    clauses: list[str] = []
    params: list[str] = []
    if worker_run_id is not None:
        clauses.append("worker_reviews.worker_run_id = ?")
        params.append(worker_run_id)
    if task_id is not None:
        clauses.append("reviews.task_id = ?")
        params.append(task_id)
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    rows = conn.execute(
        f"""
        SELECT worker_reviews.id AS worker_review_id,
               worker_reviews.worker_run_id,
               worker_reviews.created_at AS worker_review_created_at,
               reviews.*
        FROM worker_reviews
        JOIN reviews ON reviews.id = worker_reviews.review_id
        {where}
        ORDER BY worker_reviews.created_at
        """,
        params,
    ).fetchall()
    return [_worker_review_dict(row) for row in rows]


def decide_worker_run(
    conn: sqlite3.Connection,
    config: Config,
    decision: WorkerDecisionCreate,
) -> str:
    decision.validate()
    worker_run = conn.execute("SELECT * FROM worker_runs WHERE id = ?", (decision.worker_run_id,)).fetchone()
    if worker_run is None:
        raise ValueError(f"worker run not found: {decision.worker_run_id}")
    if worker_run["status"] != "reviewed":
        raise ValueError("operator decision requires worker run status reviewed")
    review = _worker_review_for_run(conn, decision.worker_run_id)
    if review is None:
        raise ValueError("operator decision requires engineering-lead worker review")
    if decision.decision == "accept" and review["verdict"] != "approve":
        raise ValueError("operator acceptance requires an approve engineering-lead review")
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
            },
        ),
    )
    timestamp = now()
    status = {
        "accept": "accepted",
        "request_changes": "changes_requested",
        "reject": "rejected",
    }[decision.decision]
    conn.execute(
        "UPDATE worker_runs SET status = ?, completed_at = ? WHERE id = ?",
        (status, timestamp, decision.worker_run_id),
    )
    task_status = {
        "accept": "merged",
        "request_changes": "changes_requested",
        "reject": "failed",
    }[decision.decision]
    transition_task(conn, config, task_id=worker_run["task_id"], new_status=task_status, actor=decision.actor)
    code_audit_trigger_id = None
    if decision.decision == "accept":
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


def create_follow_up_task_candidates_from_worker_review(
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_run_id: str,
    sprint_plan_id: str,
    actor: str = "engineering_lead",
) -> list[str]:
    review = _worker_review_for_run(conn, worker_run_id)
    if review is None:
        raise ValueError("worker follow-up candidates require engineering-lead worker review")
    if not review["required_changes"]:
        raise ValueError("worker review has no required changes")
    worker_run = conn.execute("SELECT * FROM worker_runs WHERE id = ?", (worker_run_id,)).fetchone()
    if worker_run is None:
        raise ValueError(f"worker run not found: {worker_run_id}")
    task = conn.execute("SELECT * FROM tasks WHERE id = ?", (worker_run["task_id"],)).fetchone()
    if task is None:
        raise ValueError(f"task not found: {worker_run['task_id']}")
    plan = conn.execute("SELECT * FROM sprint_plans WHERE id = ?", (sprint_plan_id,)).fetchone()
    if plan is None:
        raise ValueError(f"sprint plan not found: {sprint_plan_id}")
    if plan["project_id"] != worker_run["project_id"]:
        raise ValueError("follow-up sprint plan project must match worker review project")
    created_ids: list[str] = []
    timestamp = now()
    for index, required_change in enumerate(review["required_changes"]):
        existing = conn.execute(
            """
            SELECT sprint_task_candidate_id
            FROM worker_review_follow_up_task_candidates
            WHERE worker_review_id = ? AND required_change_index = ?
            """,
            (review["id"], index),
        ).fetchone()
        if existing is not None:
            created_ids.append(existing["sprint_task_candidate_id"])
            continue
        candidate_id = create_sprint_task_candidate(
            conn,
            config,
            _candidate_from_required_change(
                required_change,
                sprint_plan_id=sprint_plan_id,
                project_id=worker_run["project_id"],
                task=task,
                worker_run_id=worker_run_id,
                worker_review_id=review["id"],
                index=index,
            ),
            actor=actor,
        )
        conn.execute(
            """
            INSERT INTO worker_review_follow_up_task_candidates
                (id, worker_review_id, sprint_task_candidate_id, required_change_index, created_at)
            VALUES (?, ?, ?, ?, ?)
            """,
            (str(uuid.uuid4()), review["id"], candidate_id, index, timestamp),
        )
        created_ids.append(candidate_id)
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_review.follow_up_task_candidates_created",
        target_type="worker_run",
        target_id=worker_run_id,
        metadata={
            "project_id": worker_run["project_id"],
            "task_id": worker_run["task_id"],
            "worker_review_id": review["id"],
            "review_id": review["review_id"],
            "sprint_plan_id": sprint_plan_id,
            "candidate_ids": created_ids,
            "required_change_count": len(review["required_changes"]),
        },
    )
    return created_ids


def _next_attempt_number(conn: sqlite3.Connection, task_id: str) -> int:
    row = conn.execute(
        "SELECT COALESCE(MAX(attempt_number), 0) AS last_attempt FROM worker_runs WHERE task_id = ?",
        (task_id,),
    ).fetchone()
    return int(row["last_attempt"]) + 1


def _write_plan_artifact(
    conn: sqlite3.Connection,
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
    conn: sqlite3.Connection,
    worker_run: sqlite3.Row,
    tool_request_ids: list[str],
) -> None:
    if not tool_request_ids:
        return
    placeholders = ", ".join("?" for _ in tool_request_ids)
    rows = conn.execute(
        f"""
        SELECT id, project_id, task_id
        FROM tool_requests
        WHERE id IN ({placeholders})
        """,
        tool_request_ids,
    ).fetchall()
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


def _worker_run_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "task_id": row["task_id"],
        "project_id": row["project_id"],
        "context_bundle_id": row["context_bundle_id"],
        "status": row["status"],
        "attempt_number": row["attempt_number"],
        "plan_ref": row["plan_ref"],
        "result_ref": row["result_ref"],
        "tool_request_ids": json.loads(row["tool_request_ids"]),
        "model_invocation_ids": json.loads(row["model_invocation_ids"]),
        "started_by": row["started_by"],
        "started_at": row["started_at"],
        "submitted_at": row["submitted_at"],
        "completed_at": row["completed_at"],
        "metadata": json.loads(row["metadata"]),
    }


def _worker_review_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["worker_review_id"],
        "worker_run_id": row["worker_run_id"],
        "review_id": row["id"],
        "task_id": row["task_id"],
        "reviewer_role": row["reviewer_role"],
        "verdict": row["verdict"],
        "findings": json.loads(row["findings"]),
        "required_changes": json.loads(row["required_changes"]),
        "tests_reviewed": json.loads(row["tests_reviewed"]),
        "architecture_alignment": row["architecture_alignment"],
        "created_at": row["created_at"],
    }


def _worker_review_for_run(conn: sqlite3.Connection, worker_run_id: str) -> dict[str, Any] | None:
    rows = list_worker_reviews(conn, worker_run_id=worker_run_id)
    return rows[0] if rows else None


def _candidate_from_required_change(
    required_change: str,
    *,
    sprint_plan_id: str,
    project_id: str,
    task: sqlite3.Row,
    worker_run_id: str,
    worker_review_id: str,
    index: int,
) -> SprintTaskCandidateCreate:
    if not isinstance(required_change, str) or not required_change.strip():
        raise ValueError("worker review required change must be a non-empty string")
    clean_change = required_change.strip()
    test_expectations = json.loads(task["test_expectations"])
    if not test_expectations:
        test_expectations = ["manual review verifies required change"]
    return SprintTaskCandidateCreate(
        sprint_plan_id=sprint_plan_id,
        project_id=project_id,
        title=f"Address worker review change: {clean_change[:80]}",
        goal=f"Address required worker-review change for task {task['id']}: {clean_change}",
        owner_role=task["owner_role"],
        owned_paths=json.loads(task["owned_paths"]),
        acceptance_criteria=[f"required change addressed: {clean_change}"],
        test_expectations=test_expectations,
        dependencies=[f"source_task:{task['id']}"],
        required_capabilities=json.loads(task["required_capabilities"]),
        risk_notes=[
            f"source:worker_run:{worker_run_id}",
            f"source:worker_review:{worker_review_id}",
            f"required_change_index:{index}",
        ],
    )
