from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from ast import literal_eval
from typing import Any

from ..monitoring.artifacts import now, read_artifact
from ..monitoring.audit import record_event
from ..policies import make_policy_outcome, merge_readiness_policy_outcome, policy_kind, tool_execution_policy_outcome
from ..runtime.config import Config
from ..runtime.constants import MERGE_READINESS_STATUSES
from asec.review.models import MergeReadinessCreate
from .storage.repositories import merge_readiness as merge_readiness_repo
from ..monitoring.storage.repositories.artifacts import get_artifact
from ..control.storage.repositories.controls import get_worker_run_decision_approval
from ..control.storage.repositories.tasks import get_task
from ..tools.storage.repositories.tools import get_tool_request, get_tool_result
from ..worker.storage.repositories.workers import get_worker_run


def create_deterministic_merge_readiness_check(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    engineering_review_id: str,
    operator_decision_id: str,
    conflict_paths: list[str] | None = None,
    actor: str = "engineering_lead",
) -> str:
    check = build_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=worker_run_id,
        engineering_review_id=engineering_review_id,
        operator_decision_id=operator_decision_id,
        conflict_paths=conflict_paths,
    )
    return create_merge_readiness_check(conn, config, check, actor=actor)


def build_deterministic_merge_readiness_check(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    engineering_review_id: str,
    operator_decision_id: str,
    conflict_paths: list[str] | None = None,
) -> MergeReadinessCreate:
    worker_run = get_worker_run(conn, worker_run_id)
    if worker_run is None:
        raise ValueError(f"worker run not found: {worker_run_id}")
    if worker_run["result_ref"] is None:
        raise ValueError("merge readiness requires worker result artifact")
    review = _require_worker_review(conn, worker_run_id, engineering_review_id)
    approval = _require_operator_decision(conn, worker_run_id, operator_decision_id)
    task = get_task(conn, worker_run["task_id"])
    if task is None:
        raise ValueError(f"task not found: {worker_run['task_id']}")
    result = _worker_result_payload(conn, config, worker_run["result_ref"])

    blocking_reasons: list[str] = []
    checks: dict[str, str] = {}

    _check_review(review, checks, blocking_reasons)
    _check_operator_decision(approval, checks, blocking_reasons)
    _check_worker_status(worker_run, checks, blocking_reasons)
    required_test_evidence = _check_tests(task, result, checks, blocking_reasons)
    ownership_review = _check_ownership(task, result, checks, blocking_reasons)
    tool_failure_review = _check_tool_failures(conn, result, checks, blocking_reasons)
    conflict_review = _check_conflicts(conflict_paths or [], checks, blocking_reasons)

    status = _merge_status(blocking_reasons, conflict_review)
    return MergeReadinessCreate(
        worker_run_id=worker_run_id,
        engineering_review_id=engineering_review_id,
        operator_decision_id=operator_decision_id,
        status=status,
        blocking_reasons=blocking_reasons,
        checks=checks,
        required_test_evidence=required_test_evidence,
        ownership_review=ownership_review,
        tool_failure_review=tool_failure_review,
        conflict_review=conflict_review,
    )


def create_merge_readiness_check(
    conn: DatabaseConnection,
    config: Config,
    check: MergeReadinessCreate,
    *,
    actor: str = "engineering_lead",
) -> str:
    check.validate()
    if check.status not in MERGE_READINESS_STATUSES:
        raise ValueError(f"invalid merge readiness status: {check.status}")
    worker_run = get_worker_run(conn, check.worker_run_id)
    if worker_run is None:
        raise ValueError(f"worker run not found: {check.worker_run_id}")
    if worker_run["result_ref"] is None:
        raise ValueError("merge readiness requires worker result artifact")
    _require_worker_review(conn, check.worker_run_id, check.engineering_review_id)
    _require_operator_decision(conn, check.worker_run_id, check.operator_decision_id)
    check_id = str(uuid.uuid4())
    timestamp = now()
    merge_readiness_repo.insert_merge_readiness_check(
        conn,
        check_id=check_id,
        project_id=worker_run["project_id"],
        task_id=worker_run["task_id"],
        worker_run_id=check.worker_run_id,
        worker_result_artifact_id=worker_run["result_ref"],
        engineering_review_id=check.engineering_review_id,
        operator_decision_id=check.operator_decision_id,
        status=check.status,
        blocking_reasons_json=json.dumps(check.blocking_reasons, sort_keys=True),
        checks_json=json.dumps(check.checks, sort_keys=True),
        required_test_evidence_json=json.dumps(check.required_test_evidence, sort_keys=True),
        ownership_review_json=json.dumps(check.ownership_review, sort_keys=True),
        tool_failure_review_json=json.dumps(check.tool_failure_review, sort_keys=True),
        conflict_review_json=json.dumps(check.conflict_review, sort_keys=True),
        created_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="merge_readiness.created",
        target_type="merge_readiness_check",
        target_id=check_id,
        metadata={
            "project_id": worker_run["project_id"],
            "task_id": worker_run["task_id"],
            "worker_run_id": check.worker_run_id,
            "status": check.status,
            "blocking_reason_count": len(check.blocking_reasons),
            "policy_outcome": merge_readiness_policy_outcome(
                status=check.status,
                blocking_reasons=check.blocking_reasons,
            ).to_dict(),
        },
    )
    return check_id


def get_merge_readiness_check(conn: DatabaseConnection, check_id: str) -> dict[str, Any]:
    row = merge_readiness_repo.get_merge_readiness_check(conn, check_id)
    if row is None:
        raise ValueError(f"merge readiness check not found: {check_id}")
    return _merge_readiness_dict(row)


def list_merge_readiness_checks(
    conn: DatabaseConnection,
    *,
    worker_run_id: str | None = None,
    task_id: str | None = None,
    project_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None and status not in MERGE_READINESS_STATUSES:
        raise ValueError(f"invalid merge readiness status: {status}")
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [
        ("worker_run_id", worker_run_id),
        ("task_id", task_id),
        ("project_id", project_id),
        ("status", status),
    ]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    rows = merge_readiness_repo.list_merge_readiness_checks(conn, clauses=clauses, params=params)
    return [_merge_readiness_dict(row) for row in rows]


def _require_worker_review(conn: DatabaseConnection, worker_run_id: str, review_id: str) -> sqlite3.Row:
    row = merge_readiness_repo.get_worker_review_for_run(conn, worker_run_id=worker_run_id, review_id=review_id)
    if row is None:
        raise ValueError("merge readiness requires engineering-lead review for worker run")
    return row


def _require_operator_decision(conn: DatabaseConnection, worker_run_id: str, approval_id: str) -> sqlite3.Row:
    row = get_worker_run_decision_approval(conn, approval_id=approval_id, worker_run_id=worker_run_id)
    if row is None:
        raise ValueError("merge readiness requires operator decision for worker run")
    return row


def _worker_result_payload(conn: DatabaseConnection, config: Config, artifact_id: str) -> dict[str, Any]:
    artifact = get_artifact(conn, artifact_id)
    if artifact is None:
        raise ValueError(f"worker result artifact not found: {artifact_id}")
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    if not isinstance(payload, dict):
        raise ValueError("worker result artifact must contain a JSON object")
    return payload


def _check_review(review: sqlite3.Row, checks: dict[str, str], blocking_reasons: list[str]) -> None:
    if review["verdict"] == "approve":
        checks["engineering_review"] = "passed"
    else:
        checks["engineering_review"] = "blocked"
        blocking_reasons.append(f"engineering review verdict is {review['verdict']}")
    required_changes = json.loads(review["required_changes"])
    if required_changes:
        checks["review_required_changes"] = "blocked"
        blocking_reasons.append("engineering review has required changes")
    else:
        checks["review_required_changes"] = "passed"


def _check_operator_decision(approval: sqlite3.Row, checks: dict[str, str], blocking_reasons: list[str]) -> None:
    metadata = json.loads(approval["metadata"])
    worker_decision = metadata.get("worker_decision")
    if approval["decision"] == "approved" and worker_decision == "accept":
        checks["operator_decision"] = "passed"
    else:
        checks["operator_decision"] = "blocked"
        blocking_reasons.append("operator decision is not accepted")


def _check_worker_status(worker_run: sqlite3.Row, checks: dict[str, str], blocking_reasons: list[str]) -> None:
    if worker_run["status"] == "accepted":
        checks["worker_run_status"] = "passed"
    else:
        checks["worker_run_status"] = "blocked"
        blocking_reasons.append(f"worker run status is {worker_run['status']}")


def _check_tests(
    task: sqlite3.Row,
    result: dict[str, Any],
    checks: dict[str, str],
    blocking_reasons: list[str],
) -> list[str]:
    required = json.loads(task["test_expectations"])
    tests_run = _normalized_test_evidence(result.get("tests_run", []))
    test_status = result.get("test_status")
    missing = [test for test in required if test not in tests_run]
    if test_status in {"failed", "blocked"}:
        checks["test_expectations"] = "blocked"
        blocking_reasons.append(f"worker result test status is {test_status}")
    elif missing:
        checks["test_expectations"] = "blocked"
        blocking_reasons.append(f"missing required test evidence: {', '.join(missing)}")
    elif test_status == "passed":
        checks["test_expectations"] = "passed"
    elif required:
        checks["test_expectations"] = "blocked"
        blocking_reasons.append(f"worker result test status is {test_status}")
    else:
        checks["test_expectations"] = "not_required"
    return required


def _normalized_test_evidence(tests_run: Any) -> set[str]:
    evidence: set[str] = set()
    if not isinstance(tests_run, list):
        return evidence
    for item in tests_run:
        if isinstance(item, str):
            evidence.add(item)
            parsed = _parse_structured_test_evidence(item)
            if parsed is not None:
                evidence.update(_normalized_test_evidence([parsed]))
            continue
        if isinstance(item, dict):
            command = item.get("command")
            if isinstance(command, str):
                evidence.add(command)
            elif isinstance(command, list) and all(isinstance(part, str) for part in command):
                evidence.add(" ".join(command))
    return evidence


def _parse_structured_test_evidence(item: str) -> Any | None:
    for parser in (json.loads, literal_eval):
        try:
            parsed = parser(item)
        except (SyntaxError, ValueError, TypeError):
            continue
        if isinstance(parsed, dict):
            return parsed
    return None


def _check_ownership(
    task: sqlite3.Row,
    result: dict[str, Any],
    checks: dict[str, str],
    blocking_reasons: list[str],
) -> dict[str, Any]:
    owned_paths = json.loads(task["owned_paths"])
    changed_files = result.get("changed_files", [])
    violations = [path for path in changed_files if not _path_is_owned(path, owned_paths)]
    if violations:
        checks["ownership"] = "blocked"
        blocking_reasons.append(f"changed files outside owned paths: {', '.join(violations)}")
    else:
        checks["ownership"] = "passed"
    return {
        "owned_paths": owned_paths,
        "changed_files": changed_files,
        "violations": violations,
    }


def _check_tool_failures(
    conn: DatabaseConnection,
    result: dict[str, Any],
    checks: dict[str, str],
    blocking_reasons: list[str],
) -> dict[str, Any]:
    unresolved: list[dict[str, Any]] = []
    for tool_request_id in result.get("tool_request_ids", []):
        request = get_tool_request(conn, tool_request_id)
        tool_result = get_tool_result(conn, tool_request_id)
        if request is None:
            reason = "missing tool request"
            unresolved.append(
                {
                    "tool_request_id": tool_request_id,
                    "reason": reason,
                    "policy_outcome": make_policy_outcome(
                        "hard_block",
                        owner="engineering_lead",
                        retryable=False,
                        reason=reason,
                    ).to_dict(),
                }
            )
        elif request["status"] != "succeeded":
            reason = f"request status {request['status']}"
            policy_outcome = make_policy_outcome(
                "retryable_block",
                owner="tool_executor",
                retryable=True,
                reason=reason,
            ).to_dict()
            unresolved.append(
                {
                    "tool_request_id": tool_request_id,
                    "reason": reason,
                    "policy_outcome": policy_outcome,
                }
            )
        elif tool_result is None:
            reason = "missing tool result"
            unresolved.append(
                {
                    "tool_request_id": tool_request_id,
                    "reason": reason,
                    "policy_outcome": make_policy_outcome(
                        "retryable_block",
                        owner="tool_executor",
                        retryable=True,
                        reason=reason,
                    ).to_dict(),
                }
            )
        else:
            policy_outcome = _tool_result_policy_outcome(tool_result)
            if policy_kind(policy_outcome) == "accept":
                continue
            unresolved.append(
                {
                    "tool_request_id": tool_request_id,
                    "reason": f"tool result {tool_result['error_class']} exit {tool_result['exit_code']}",
                    "policy_outcome": policy_outcome,
                }
            )
    if unresolved:
        checks["tool_failures"] = "blocked"
        blocking_reasons.append("unresolved tool failures are present")
    else:
        checks["tool_failures"] = "passed"
    return {"unresolved_failures": unresolved}


def _tool_result_policy_outcome(tool_result: sqlite3.Row) -> dict[str, Any]:
    return tool_execution_policy_outcome(
        status="succeeded" if tool_result["exit_code"] == 0 else "failed",
        error_class=tool_result["error_class"],
        allowlist_request_id=None,
        reason=tool_result["result_summary"],
    ).to_dict()


def _check_conflicts(
    conflict_paths: list[str],
    checks: dict[str, str],
    blocking_reasons: list[str],
) -> dict[str, Any]:
    if conflict_paths:
        checks["conflicts"] = "needs_reconciliation"
        blocking_reasons.append(f"merge conflicts detected: {', '.join(conflict_paths)}")
        return {"status": "conflicts_detected", "conflict_paths": conflict_paths}
    checks["conflicts"] = "passed"
    return {"status": "clean", "conflict_paths": []}


def _merge_status(blocking_reasons: list[str], conflict_review: dict[str, Any]) -> str:
    if conflict_review["conflict_paths"]:
        return "needs_reconciliation"
    if blocking_reasons:
        return "blocked"
    return "ready"


def _path_is_owned(path: str, owned_paths: list[str]) -> bool:
    normalized = path.strip("/")
    for owned_path in owned_paths:
        owned = owned_path.strip("/")
        if normalized == owned or normalized.startswith(f"{owned}/"):
            return True
    return False


def _merge_readiness_dict(row: sqlite3.Row) -> dict[str, Any]:
    status = row["status"]
    blocking_reasons = json.loads(row["blocking_reasons"])
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "worker_run_id": row["worker_run_id"],
        "worker_result_artifact_id": row["worker_result_artifact_id"],
        "engineering_review_id": row["engineering_review_id"],
        "operator_decision_id": row["operator_decision_id"],
        "status": status,
        "blocking_reasons": blocking_reasons,
        "checks": json.loads(row["checks"]),
        "required_test_evidence": json.loads(row["required_test_evidence"]),
        "ownership_review": json.loads(row["ownership_review"]),
        "tool_failure_review": json.loads(row["tool_failure_review"]),
        "conflict_review": json.loads(row["conflict_review"]),
        "created_at": row["created_at"],
        "policy_outcome": merge_readiness_policy_outcome(
            status=status,
            blocking_reasons=blocking_reasons,
        ).to_dict(),
    }
