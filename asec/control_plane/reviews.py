from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from typing import Any

from asec.runtime.config import Config
from asec.worker.models import WorkerDecisionCreate
from asec.worker.workers import decide_worker_run, get_worker_run


def apply_worker_run_decision(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    decision: str,
    reason: str,
    actor: str = "operator",
) -> dict[str, Any]:
    existing = get_worker_run(conn, worker_run_id)
    approval_id = decide_worker_run(
        conn,
        config,
        WorkerDecisionCreate(
            worker_run_id=worker_run_id,
            decision=decision,
            actor=actor,
            reason=reason,
        ),
    )
    worker_run = get_worker_run(conn, worker_run_id)
    return {
        "applied": True,
        "approval_id": approval_id,
        "decision": decision,
        "worker_run_id": worker_run_id,
        "worker_run_status": worker_run["status"],
        "task_id": worker_run["task_id"],
    }
