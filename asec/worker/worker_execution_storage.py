"""Persistence helpers for worker execution side records."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from ..runtime.config import Config
from .models import WorkerResultCreate
from .path_expansions import PathExpansionRequestCreate, create_path_expansion_request
from .storage.repositories import worker_execution as worker_execution_repo
from .workers import submit_worker_result


def attach_model_invocation_ids(
    conn: DatabaseConnection,
    worker_run_id: str,
    invocation_ids: list[str],
) -> None:
    row = worker_execution_repo.get_worker_run_invocation_ids(conn, worker_run_id)
    if row is None:
        raise ValueError(f"worker run not found: {worker_run_id}")
    current = json.loads(row["model_invocation_ids"])
    worker_execution_repo.update_worker_run_invocation_ids(
        conn,
        worker_run_id=worker_run_id,
        model_invocation_ids_json=json.dumps(current + invocation_ids),
    )


def record_path_expansion_requests(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    task_id: str,
    requests: list[dict[str, Any]],
    actor: str,
) -> list[str]:
    request_ids: list[str] = []
    for request in requests:
        request_ids.append(
            create_path_expansion_request(
                conn,
                config,
                PathExpansionRequestCreate(
                    task_id=task_id,
                    worker_run_id=worker_run_id,
                    requested_paths=[str(path) for path in request.get("requested_paths", [])],
                    reason=str(request.get("reason") or ""),
                    deliverable_ids=[str(item) for item in request.get("deliverable_ids", [])],
                    evidence=[str(item) for item in request.get("evidence", [])],
                    requested_by=actor,
                ),
                actor=actor,
            )
        )
    return request_ids


def submit_execution_result(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    changed_files: list[str],
    diff: str | None,
    tool_request_ids: list[str],
    tests_run: list[str],
    test_status: str,
    failures: list[str],
    failure_records: list[dict[str, Any]],
    acceptance_criteria_coverage: list[str],
    validation_obligations: list[dict[str, Any]],
    deliverables: list[dict[str, Any]],
    path_expansion_requests: list[dict[str, Any]],
    notes: str,
    blocker_report: dict[str, Any] | None,
    structured_report: dict[str, Any],
    metadata: dict[str, Any] | None = None,
    actor: str,
) -> str:
    return submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=worker_run_id,
            changed_files=changed_files,
            diff=diff,
            tool_request_ids=tool_request_ids,
            tests_run=tests_run,
            test_status=test_status,
            failures=failures,
            failure_records=failure_records,
            acceptance_criteria_coverage=acceptance_criteria_coverage,
            validation_obligations=validation_obligations,
            deliverables=deliverables,
            path_expansion_requests=path_expansion_requests,
            notes=notes,
            blocker_report=blocker_report,
            structured_report=structured_report or {},
            metadata=metadata or {},
        ),
        actor=actor,
    )
