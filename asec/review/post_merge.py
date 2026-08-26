from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now, write_artifact
from ..monitoring.audit import record_event
from ..policies import post_merge_validation_policy_outcome
from ..runtime.config import Config
from ..runtime.constants import POST_MERGE_VALIDATION_STATUSES
from asec.review.models import PostMergeValidationCreate
from .storage.repositories import review_controls as review_repo


def create_post_merge_validation(
    conn: DatabaseConnection,
    config: Config,
    validation: PostMergeValidationCreate,
    *,
    actor: str = "operator",
) -> str:
    validation.validate()
    if validation.status not in POST_MERGE_VALIDATION_STATUSES:
        raise ValueError(f"invalid post-merge validation status: {validation.status}")
    check = review_repo.get_merge_readiness_check(conn, validation.merge_readiness_check_id)
    if check is None:
        raise ValueError(f"merge readiness check not found: {validation.merge_readiness_check_id}")
    if check["status"] != "ready":
        raise ValueError("post-merge validation requires ready merge-readiness check")
    validation_id = str(uuid.uuid4())
    timestamp = now()
    payload = {
        "id": validation_id,
        "project_id": check["project_id"],
        "task_id": check["task_id"],
        "worker_run_id": check["worker_run_id"],
        "merge_readiness_check_id": validation.merge_readiness_check_id,
        "commit_ref": validation.commit_ref,
        "commands_run": validation.commands_run,
        "status": validation.status,
        "failures": validation.failures,
        "policy_outcome": post_merge_validation_policy_outcome(
            status=validation.status,
            failures=validation.failures,
            reason=f"post-merge validation status is {validation.status}",
        ).to_dict(),
        "artifact_refs": validation.artifact_refs,
        "follow_up_recommendation": validation.follow_up_recommendation,
        "metadata": validation.metadata,
        "created_at": timestamp,
    }
    report_ref = write_artifact(
        conn,
        config,
        "post_merge_validation",
        payload,
        created_by=actor,
        project_id=check["project_id"],
        task_id=check["task_id"],
    )
    review_repo.insert_post_merge_validation(
        conn,
        validation_id=validation_id,
        project_id=check["project_id"],
        task_id=check["task_id"],
        worker_run_id=check["worker_run_id"],
        merge_readiness_check_id=validation.merge_readiness_check_id,
        commit_ref=validation.commit_ref,
        commands_run_json=json.dumps(validation.commands_run),
        status=validation.status,
        failures_json=json.dumps(validation.failures),
        artifact_refs_json=json.dumps(validation.artifact_refs),
        follow_up_recommendation=validation.follow_up_recommendation,
        metadata_json=json.dumps(validation.metadata, sort_keys=True),
        report_ref=report_ref,
        created_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="post_merge_validation.created",
        target_type="post_merge_validation",
        target_id=validation_id,
        metadata={
            "project_id": check["project_id"],
            "task_id": check["task_id"],
            "worker_run_id": check["worker_run_id"],
            "merge_readiness_check_id": validation.merge_readiness_check_id,
            "status": validation.status,
            "report_ref": report_ref,
            "failure_count": len(validation.failures),
            "policy_outcome": post_merge_validation_policy_outcome(
                status=validation.status,
                failures=validation.failures,
                reason=f"post-merge validation status is {validation.status}",
            ).to_dict(),
        },
    )
    return validation_id


def get_post_merge_validation(conn: DatabaseConnection, validation_id: str) -> dict[str, Any]:
    row = review_repo.get_post_merge_validation(conn, validation_id)
    if row is None:
        raise ValueError(f"post-merge validation not found: {validation_id}")
    return _post_merge_validation_dict(row)


def list_post_merge_validations(
    conn: DatabaseConnection,
    *,
    project_id: str | None = None,
    task_id: str | None = None,
    worker_run_id: str | None = None,
    merge_readiness_check_id: str | None = None,
    status: str | None = None,
) -> list[dict[str, Any]]:
    if status is not None and status not in POST_MERGE_VALIDATION_STATUSES:
        raise ValueError(f"invalid post-merge validation status: {status}")
    clauses: list[str] = []
    params: list[str] = []
    for column, value in [
        ("project_id", project_id),
        ("task_id", task_id),
        ("worker_run_id", worker_run_id),
        ("merge_readiness_check_id", merge_readiness_check_id),
        ("status", status),
    ]:
        if value is not None:
            clauses.append(f"{column} = ?")
            params.append(value)
    rows = review_repo.list_post_merge_validations(conn, clauses=clauses, params=params)
    return [_post_merge_validation_dict(row) for row in rows]


def _post_merge_validation_dict(row: sqlite3.Row) -> dict[str, Any]:
    status = row["status"]
    failures = json.loads(row["failures"])
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "task_id": row["task_id"],
        "worker_run_id": row["worker_run_id"],
        "merge_readiness_check_id": row["merge_readiness_check_id"],
        "commit_ref": row["commit_ref"],
        "commands_run": json.loads(row["commands_run"]),
        "status": status,
        "failures": failures,
        "artifact_refs": json.loads(row["artifact_refs"]),
        "follow_up_recommendation": row["follow_up_recommendation"],
        "metadata": json.loads(row["metadata"]),
        "report_ref": row["report_ref"],
        "created_at": row["created_at"],
        "policy_outcome": post_merge_validation_policy_outcome(
            status=status,
            failures=failures,
            reason=f"post-merge validation status is {status}",
        ).to_dict(),
    }
