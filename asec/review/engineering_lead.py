from __future__ import annotations

import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from .quality_benchmarks import get_project_regression_benchmarks
from .related_work import build_related_work_packet, build_worker_run_summary, task_status
from .storage.repositories import engineering_lead as engineering_lead_repo
from .triage_policy import decide_worker_triage


def triage_worker_result(
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_run_id: str,
    sprint_plan_id: str | None = None,
) -> dict[str, Any]:
    subject = build_worker_run_summary(conn, config, worker_run_id)
    packet = build_related_work_packet(conn, config, worker_run_id=worker_run_id)
    result = subject["result"]
    decision = decide_worker_triage(
        result,
        related_work_packet=packet,
        existing_follow_up=_existing_blocker_follow_up(conn, worker_run_id),
        sprint_plan_id=sprint_plan_id,
    )
    return {
        "worker_run_id": worker_run_id,
        "task_id": subject["task_id"],
        "project_id": subject["project_id"],
        "recommended_action": decision.recommended_action,
        "recommended_operator_decision": decision.recommended_operator_decision,
        "reason": decision.reason,
        "repo_regression_benchmarks": get_project_regression_benchmarks(conn, subject["project_id"]),
        "related_work_packet": packet,
    }


def ensure_worker_blocker_follow_up_relation(
    conn: sqlite3.Connection,
    config: Config,
    *,
    worker_run_id: str,
    sprint_task_candidate_id: str,
    blocker_key: str = "relevancy_superseding_follow_up",
    actor: str = "engineering_lead",
) -> str:
    existing = engineering_lead_repo.get_worker_blocker_follow_up_by_candidate(
        conn, worker_run_id=worker_run_id, sprint_task_candidate_id=sprint_task_candidate_id
    )
    if existing is not None:
        return existing["sprint_task_candidate_id"]
    keyed = engineering_lead_repo.get_worker_blocker_follow_up_by_key(
        conn, worker_run_id=worker_run_id, blocker_key=blocker_key
    )
    if keyed is not None:
        return keyed["sprint_task_candidate_id"]
    engineering_lead_repo.insert_worker_blocker_follow_up(
        conn,
        link_id=str(uuid.uuid4()),
        worker_run_id=worker_run_id,
        sprint_task_candidate_id=sprint_task_candidate_id,
        blocker_key=blocker_key,
        created_at=now(),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="worker_blocker.follow_up_relation_created",
        target_type="worker_run",
        target_id=worker_run_id,
        metadata={"sprint_task_candidate_id": sprint_task_candidate_id, "blocker_key": blocker_key},
    )
    return sprint_task_candidate_id

def _existing_blocker_follow_up(conn: sqlite3.Connection, worker_run_id: str) -> dict[str, Any] | None:
    row = engineering_lead_repo.get_worker_blocker_follow_up_candidate_for_run(conn, worker_run_id)
    if row is None:
        return None
    return {
        "kind": "sprint_task_candidate",
        "id": row["id"],
        "promoted_task_id": row["promoted_task_id"],
        "promoted_task_status": task_status(conn, row["promoted_task_id"]),
        "status": row["status"],
        "title": row["title"],
    }
