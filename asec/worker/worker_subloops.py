"""Public facade for worker-subloop lifecycle, execution, and escalation.

Worker subloops are the bounded retry loops used inside worker-team execution.
Lifecycle records live in `subloop_lifecycle.py`; attempt persistence lives in
`subloop_attempts.py`; execution/retry orchestration lives in
`subloop_execution.py`; local review lives in `subloop_local_review.py`.

This facade preserves the existing worker-domain API while keeping terminal
operator escalation close to the public subloop surface.
"""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
from typing import Any

from ..monitoring.audit import record_event
from ..runtime.config import Config
from .storage.repositories import worker_subloops as subloop_repo
from .subloop_attempts import list_worker_attempts, record_worker_attempt, update_worker_attempt_review
from .subloop_escalation import escalation_result_from_metadata, terminal_escalation_payload
from .subloop_execution import (
    execute_worker_subloop_attempt_async,
    execute_worker_subloop_attempt,
    retry_worker_subloop_attempt_async,
    retry_worker_subloop_attempt,
    run_worker_subloop_until_terminal_async,
    run_worker_subloop_until_terminal,
)
from .subloop_lifecycle import (
    complete_worker_subloop,
    create_worker_subloop,
    extend_worker_subloop_attempt_limit,
    get_worker_subloop,
    list_worker_subloops,
    reopen_worker_subloop_for_retry,
)
from .subloop_local_review import review_worker_subloop_attempt
from .subloop_results import WorkerSubloopEscalationResult
from .subloop_views import subloop_dict


def escalate_worker_subloop_terminal(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_subloop_id: str,
    actor: str = "orchestrator",
) -> WorkerSubloopEscalationResult:
    subloop_row = subloop_repo.get_worker_subloop(conn, worker_subloop_id)
    if subloop_row is None:
        raise ValueError(f"worker subloop not found: {worker_subloop_id}")
    subloop = subloop_dict(subloop_row)
    if subloop["status"] in {"created", "running"}:
        raise ValueError(f"worker subloop is not terminal: {subloop['status']}")
    attempts = list_worker_attempts(conn, worker_subloop_id)
    if not attempts:
        raise ValueError("worker subloop escalation requires at least one attempt")
    latest_attempt = attempts[-1]
    worker_run = subloop_repo.get_worker_run(conn, latest_attempt["worker_run_id"])
    if worker_run is None:
        raise ValueError(f"worker run not found: {latest_attempt['worker_run_id']}")
    if worker_run["status"] not in {"reviewed", "accepted"}:
        raise ValueError("worker subloop escalation requires final worker run status reviewed or accepted")

    existing = subloop["metadata"].get("escalation")
    if isinstance(existing, dict):
        return escalation_result_from_metadata(
            subloop,
            latest_attempt,
            existing,
            already_escalated=True,
        )

    payload = terminal_escalation_payload(subloop, latest_attempt)
    metadata = {**subloop["metadata"], "escalation": payload}
    subloop_repo.update_worker_subloop_metadata(
        conn,
        worker_subloop_id=worker_subloop_id,
        metadata_json=json.dumps(metadata, sort_keys=True),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_subloop.escalated",
        target_type="worker_subloop",
        target_id=worker_subloop_id,
        metadata=payload,
    )
    return escalation_result_from_metadata(
        subloop,
        latest_attempt,
        payload,
        already_escalated=False,
    )
