from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from dataclasses import dataclass, field
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..policies import path_expansion_policy_outcome
from ..runtime.config import Config
from ..tools.locks import expire_locks
from ..model_clients.base import ModelClient, ModelRequest
from ..model_clients.runtime_ledger import complete_model_with_runtime_ledger
from ..control.ownership import is_owned_path, normalize_relative
from .storage.repositories import path_expansions as path_repo
from ..tracing import TraceContext, TraceEventCreate, record_trace_event


PATH_EXPANSION_STATUSES = {"requested", "approved", "denied", "operator_required", "expired", "revoked"}


@dataclass(frozen=True)
class PathExpansionRequestCreate:
    task_id: str
    worker_run_id: str
    requested_paths: list[str]
    reason: str
    deliverable_ids: list[str] = field(default_factory=list)
    evidence: list[str] = field(default_factory=list)
    requested_by: str = "worker"

    def validate(self) -> "PathExpansionRequestCreate":
        if not self.task_id.strip():
            raise ValueError("path expansion task_id is required")
        if not self.worker_run_id.strip():
            raise ValueError("path expansion worker_run_id is required")
        if not self.requested_paths:
            raise ValueError("path expansion requested_paths must not be empty")
        if not self.reason.strip():
            raise ValueError("path expansion reason is required")
        return self


def create_path_expansion_request(
    conn: DatabaseConnection,
    config: Config,
    request: PathExpansionRequestCreate,
    *,
    actor: str = "worker",
) -> str:
    request.validate()
    task = path_repo.get_task_project(conn, request.task_id)
    if task is None:
        raise ValueError(f"task not found: {request.task_id}")
    worker_run = path_repo.get_worker_run_task(conn, request.worker_run_id)
    if worker_run is None:
        raise ValueError(f"worker run not found: {request.worker_run_id}")
    if worker_run["task_id"] != request.task_id:
        raise ValueError("path expansion worker run does not belong to task")
    normalized_paths = _normalize_requested_paths(config, request.requested_paths)
    request_id = str(uuid.uuid4())
    path_repo.insert_path_expansion_request(
        conn,
        request_id=request_id,
        project_id=task["project_id"],
        task_id=request.task_id,
        worker_run_id=request.worker_run_id,
        requested_paths_json=json.dumps(normalized_paths),
        reason=request.reason.strip(),
        deliverable_ids_json=json.dumps([str(item) for item in request.deliverable_ids]),
        evidence_json=json.dumps([str(item) for item in request.evidence]),
        created_at=now(),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="path_expansion.requested",
        target_type="path_expansion_request",
        target_id=request_id,
        metadata={
            "task_id": request.task_id,
            "worker_run_id": request.worker_run_id,
            "requested_paths": normalized_paths,
            "policy_outcome": path_expansion_policy_outcome(
                status="requested",
                reason=request.reason.strip(),
            ).to_dict(),
        },
    )
    return request_id


async def review_path_expansion_request(
    conn: DatabaseConnection,
    config: Config,
    request_id: str,
    *,
    actor: str = "team_lead",
    team_lead_client: ModelClient | None = None,
) -> dict[str, Any]:
    row = path_repo.get_path_expansion_request(conn, request_id)
    if row is None:
        raise ValueError(f"path expansion request not found: {request_id}")
    if row["status"] != "requested":
        return _request_dict(row)
    task = path_repo.get_task_owned_paths(conn, row["task_id"])
    if task is None:
        raise ValueError(f"task not found: {row['task_id']}")
    requested_paths = json.loads(row["requested_paths"])
    owned_paths = json.loads(task["owned_paths"])
    status, reason, used_model_review = await _review_decision(
        conn,
        config,
        task_id=row["task_id"],
        request_id=request_id,
        requested_paths=requested_paths,
        owned_paths=owned_paths,
        argument=row["reason"],
        deliverable_ids=json.loads(row["deliverable_ids"]),
        evidence=json.loads(row["evidence"]),
        team_lead_client=team_lead_client,
    )
    timestamp = now()
    path_repo.update_path_expansion_review(
        conn,
        request_id=request_id,
        status=status,
        reviewed_by=actor,
        review_reason=reason,
        reviewed_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type=f"path_expansion.{status}",
        target_type="path_expansion_request",
        target_id=request_id,
        metadata={
            "task_id": row["task_id"],
            "worker_run_id": row["worker_run_id"],
            "requested_paths": requested_paths,
            "reason": reason,
            "policy_outcome": path_expansion_policy_outcome(status=status, reason=reason).to_dict(),
        },
    )
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type="path_expansion.decision.recorded",
            actor=actor,
            source="path_expansion.review",
            summary=f"Path expansion review decided {status}",
            context=TraceContext(project_id=row["project_id"], task_id=row["task_id"], worker_run_id=row["worker_run_id"]),
            target_type="path_expansion_request",
            target_id=request_id,
            status=status,
            metadata={
                "requested_paths": requested_paths,
                "owned_paths": owned_paths,
                "reason": reason,
                "reviewed_by": actor,
                "used_model_review": used_model_review,
                "policy_outcome": path_expansion_policy_outcome(status=status, reason=reason).to_dict(),
            },
        ),
    )
    reviewed = path_repo.get_path_expansion_request(conn, request_id)
    return _request_dict(reviewed)


def revoke_path_expansion_request(
    conn: DatabaseConnection,
    config: Config,
    request_id: str,
    *,
    actor: str = "operator",
    reason: str = "manual operator revocation",
) -> dict[str, Any]:
    row = path_repo.get_path_expansion_request(conn, request_id)
    if row is None:
        raise ValueError(f"path expansion request not found: {request_id}")
    if row["status"] != "approved":
        raise ValueError("only approved path expansion requests can be revoked")
    timestamp = now()
    revocation_reason = reason.strip() or "manual operator revocation"
    path_repo.revoke_path_expansion_request(
        conn,
        request_id=request_id,
        reviewed_by=actor,
        reason=revocation_reason,
        revoked_at=timestamp,
    )
    requested_paths = json.loads(row["requested_paths"])
    record_event(
        conn,
        config,
        actor=actor,
        event_type="path_expansion.revoked",
        target_type="path_expansion_request",
        target_id=request_id,
        metadata={
            "task_id": row["task_id"],
            "worker_run_id": row["worker_run_id"],
            "requested_paths": requested_paths,
            "reason": revocation_reason,
            "policy_outcome": path_expansion_policy_outcome(status="revoked", reason=revocation_reason).to_dict(),
        },
    )
    reviewed = path_repo.get_path_expansion_request(conn, request_id)
    return _request_dict(reviewed)


def approved_paths_for_task(conn: DatabaseConnection, task_id: str) -> list[str]:
    rows = path_repo.list_approved_path_expansion_paths_for_task(conn, task_id)
    paths: list[str] = []
    for row in rows:
        paths.extend(str(path) for path in json.loads(row["requested_paths"]))
    return sorted(set(paths))


def get_path_expansion_request(conn: DatabaseConnection, request_id: str) -> dict[str, Any]:
    row = path_repo.get_path_expansion_request(conn, request_id)
    if row is None:
        raise ValueError(f"path expansion request not found: {request_id}")
    return _request_dict(row)


def list_path_expansion_requests(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    worker_run_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None and status not in PATH_EXPANSION_STATUSES:
        raise ValueError(f"invalid path expansion status: {status}")
    clauses: list[str] = []
    params: list[str] = []
    for column, value in (
        ("project_id", project_id),
        ("task_id", task_id),
        ("worker_run_id", worker_run_id),
        ("status", status),
    ):
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    rows = path_repo.list_path_expansion_requests(conn, clauses=clauses, params=params)
    return [_request_dict(row) for row in rows]


def expire_approved_path_expansions_for_task(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    actor: str = "team_lead",
    reason: str = "worker task completed and was approved by team lead",
) -> list[str]:
    rows = path_repo.list_approved_path_expansions_for_task(conn, task_id)
    expired_ids: list[str] = []
    timestamp = now()
    for row in rows:
        path_repo.expire_path_expansion_request(conn, request_id=row["id"], expired_at=timestamp, reason=reason)
        expired_ids.append(row["id"])
        record_event(
            conn,
            config,
            actor=actor,
            event_type="path_expansion.expired",
            target_type="path_expansion_request",
            target_id=row["id"],
            metadata={
                "task_id": task_id,
                "requested_paths": json.loads(row["requested_paths"]),
                "reason": reason,
                "policy_outcome": path_expansion_policy_outcome(status="expired", reason=reason).to_dict(),
            },
        )
    return expired_ids


def effective_owned_paths(conn: DatabaseConnection, task_id: str) -> list[str]:
    task = path_repo.get_task_owned_paths(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    return sorted(set(json.loads(task["owned_paths"]) + approved_paths_for_task(conn, task_id)))


def path_expansion_prompt_payload(conn: DatabaseConnection, task_id: str) -> dict[str, Any]:
    rows = path_repo.list_path_expansion_prompt_rows_for_task(conn, task_id)
    return {
        "effective_owned_paths": effective_owned_paths(conn, task_id),
        "requests": [_request_dict(row) for row in rows],
    }


async def _review_decision(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    request_id: str,
    requested_paths: list[str],
    owned_paths: list[str],
    argument: str,
    deliverable_ids: list[str],
    evidence: list[str],
    team_lead_client: ModelClient | None,
) -> tuple[str, str, bool]:
    for path in requested_paths:
        try:
            normalize_relative(config.root, path)
        except ValueError:
            return "operator_required", f"Requested path is outside the repository: {path}", False
        if is_owned_path(config.root, path, owned_paths):
            return "denied", f"Requested path is already inside task owned_paths: {path}", False
    conflict = _conflicting_path(conn, config, task_id=task_id, request_id=request_id, requested_paths=requested_paths)
    if conflict is not None:
        return "operator_required", conflict, False
    if team_lead_client is None:
        return (
            "operator_required",
            "Team lead model review is required to evaluate the path expansion argument.",
            False,
        )
    status, reason = await _model_argument_review(
        conn,
        config,
        team_lead_client,
        task_id=task_id,
        request_id=request_id,
        requested_paths=requested_paths,
        argument=argument,
        deliverable_ids=deliverable_ids,
        evidence=evidence,
        owned_paths=owned_paths,
    )
    return status, reason, True


async def _model_argument_review(
    conn: DatabaseConnection,
    config: Config,
    team_lead_client: ModelClient,
    *,
    task_id: str,
    request_id: str,
    requested_paths: list[str],
    argument: str,
    deliverable_ids: list[str],
    evidence: list[str],
    owned_paths: list[str],
) -> tuple[str, str]:
    payload = {
        "requested_paths": requested_paths,
        "current_owned_paths": owned_paths,
        "worker_argument": argument,
        "deliverable_ids": deliverable_ids,
        "evidence": evidence,
        "decision_rules": [
            "approve only when the argument explains why the requested path is needed for the assigned deliverable",
            "deny when the request is vague, too broad, or lacks actionable evidence",
            "give constructive feedback that tells the worker exactly what to clarify or narrow",
        ],
        "response_schema": {
            "decision": "approve or deny",
            "reason": "short constructive reason",
            "feedback": ["optional actionable feedback item"],
        },
    }
    trace_context = TraceContext(task_id=task_id).with_model_invocation(str(uuid.uuid4()))
    request = ModelRequest(
        prompt=json.dumps(payload, indent=2, sort_keys=True),
        system_prompt=(
            "You are a team lead reviewing a worker path expansion argument. "
            "Return only a JSON object matching the response schema."
        ),
        metadata={"role": "team_lead", "purpose": "path_expansion_argument_review", "task_id": task_id},
    )
    response = await complete_model_with_runtime_ledger(
        conn,
        config,
        team_lead_client,
        request,
        context=trace_context,
        actor="team_lead",
        role="team_lead",
        operation="path_expansion_argument_review",
        source="model.team_lead",
        fallback_model="team-lead-client",
        metadata={"task_id": task_id, "path_expansion_request_id": request_id},
    )
    if response.exit_code != 0:
        return "denied", "Team lead model could not review the path expansion argument; provide clearer deliverable-specific evidence."
    try:
        parsed = _parse_json_object(response.content)
    except ValueError:
        return "denied", "Team lead model returned an invalid path expansion review; provide clearer deliverable-specific evidence."
    decision = str(parsed.get("decision", "")).strip().lower()
    reason = str(parsed.get("reason", "")).strip()
    feedback = parsed.get("feedback", [])
    if not reason:
        reason = "Team lead model did not provide a usable reason."
    if decision == "approve":
        return "approved", reason
    feedback_text = "; ".join(str(item).strip() for item in feedback if str(item).strip())
    if feedback_text:
        reason = f"{reason} Feedback: {feedback_text}"
    return "denied", reason


def _parse_json_object(content: str) -> dict[str, Any]:
    stripped = content.strip()
    try:
        parsed = json.loads(stripped)
    except json.JSONDecodeError:
        start = stripped.find("{")
        end = stripped.rfind("}")
        if start == -1 or end == -1 or end <= start:
            raise ValueError("model response did not contain a JSON object") from None
        parsed = json.loads(stripped[start : end + 1])
    if not isinstance(parsed, dict):
        raise ValueError("model response JSON must be an object")
    return parsed


def _conflicting_path(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    request_id: str,
    requested_paths: list[str],
) -> str | None:
    expire_locks(conn)
    lock_rows = path_repo.list_locks_for_conflict_check(conn)
    for row in lock_rows:
        if not row["key"].startswith("path:"):
            continue
        locked_path = row["key"][len("path:") :]
        if any(_paths_overlap(config, locked_path, requested_path) for requested_path in requested_paths):
            return f"Requested path conflicts with active lock {row['key']} held by {row['owner']}."
    requested_rows = path_repo.list_pending_path_expansion_conflicts(conn, request_id)
    for row in requested_rows:
        other_paths = json.loads(row["requested_paths"])
        if any(_paths_overlap(config, left, right) for left in requested_paths for right in other_paths):
            return f"Requested path conflicts with pending path expansion {row['id']} for task {row['task_id']}."
    task_rows = path_repo.list_active_task_owned_path_conflicts(conn, task_id)
    for row in task_rows:
        other_owned_paths = json.loads(row["owned_paths"])
        if any(_paths_overlap(config, left, right) for left in requested_paths for right in other_owned_paths):
            return f"Requested path conflicts with active task {row['id']} owned paths."
    return None


def _paths_overlap(config: Config, left: str, right: str) -> bool:
    left_path = normalize_relative(config.root, left)
    right_path = normalize_relative(config.root, right)
    return left_path == right_path or left_path in right_path.parents or right_path in left_path.parents


def _normalize_requested_paths(config: Config, requested_paths: list[str]) -> list[str]:
    return sorted({normalize_relative(config.root, path).as_posix() for path in requested_paths})


def _request_dict(row: sqlite3.Row) -> dict[str, Any]:
    status = row["status"]
    reason = (
        row["review_reason"]
        or (row["expiration_reason"] if "expiration_reason" in row.keys() else None)
        or (row["revocation_reason"] if "revocation_reason" in row.keys() else None)
        or row["reason"]
    )
    return {
        "id": row["id"],
        "project_id": row["project_id"] if "project_id" in row.keys() else None,
        "task_id": row["task_id"],
        "worker_run_id": row["worker_run_id"] if "worker_run_id" in row.keys() else None,
        "requested_paths": json.loads(row["requested_paths"]),
        "reason": row["reason"],
        "deliverable_ids": json.loads(row["deliverable_ids"]),
        "evidence": json.loads(row["evidence"]),
        "status": status,
        "reviewed_by": row["reviewed_by"],
        "review_reason": row["review_reason"],
        "created_at": row["created_at"] if "created_at" in row.keys() else None,
        "reviewed_at": row["reviewed_at"] if "reviewed_at" in row.keys() else None,
        "expired_at": row["expired_at"] if "expired_at" in row.keys() else None,
        "expiration_reason": row["expiration_reason"] if "expiration_reason" in row.keys() else None,
        "revoked_at": row["revoked_at"] if "revoked_at" in row.keys() else None,
        "revocation_reason": row["revocation_reason"] if "revocation_reason" in row.keys() else None,
        "policy_outcome": path_expansion_policy_outcome(status=status, reason=reason).to_dict(),
    }
