"""Follow-up sprint-task candidate creation from worker review/blocker output."""

from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..planning.models import SprintTaskCandidateCreate
from ..planning.sprint_tasks import create_sprint_task_candidate
from ..runtime.config import Config
from .storage.repositories import workers as worker_repo
from .worker_blockers import (
    create_follow_up_task_candidate_from_worker_blocker as _create_follow_up_task_candidate_from_worker_blocker,
)
from .worker_reviews import worker_review_for_run


def create_follow_up_task_candidates_from_worker_review(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    sprint_plan_id: str,
    actor: str = "engineering_lead",
) -> list[str]:
    review = worker_review_for_run(conn, worker_run_id)
    if review is None:
        raise ValueError("worker follow-up candidates require engineering-lead worker review")
    if not review["required_changes"]:
        raise ValueError("worker review has no required changes")
    worker_run = worker_repo.get_worker_run(conn, worker_run_id)
    if worker_run is None:
        raise ValueError(f"worker run not found: {worker_run_id}")
    task = worker_repo.get_task(conn, worker_run["task_id"])
    if task is None:
        raise ValueError(f"task not found: {worker_run['task_id']}")
    plan = worker_repo.get_sprint_plan(conn, sprint_plan_id)
    if plan is None:
        raise ValueError(f"sprint plan not found: {sprint_plan_id}")
    if plan["project_id"] != worker_run["project_id"]:
        raise ValueError("follow-up sprint plan project must match worker review project")
    created_ids: list[str] = []
    timestamp = now()
    for index, required_change in enumerate(review["required_changes"]):
        existing = worker_repo.get_worker_review_follow_up_link(
            conn,
            worker_review_id=review["id"],
            required_change_index=index,
        )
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
        worker_repo.insert_worker_review_follow_up_link(
            conn,
            link_id=str(uuid.uuid4()),
            worker_review_id=review["id"],
            sprint_task_candidate_id=candidate_id,
            required_change_index=index,
            created_at=timestamp,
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


def create_follow_up_task_candidate_from_worker_blocker(
    conn: DatabaseConnection,
    config: Config,
    *,
    worker_run_id: str,
    sprint_plan_id: str,
    actor: str = "engineering_lead",
) -> str:
    return _create_follow_up_task_candidate_from_worker_blocker(
        conn,
        config,
        worker_run_id=worker_run_id,
        sprint_plan_id=sprint_plan_id,
        actor=actor,
    )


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
