from __future__ import annotations

import json
import sqlite3
import uuid

from .artifacts import now
from .audit import record_event
from .config import Config
from .constants import FAILURE_CATEGORIES, RESOLUTION_STRATEGIES
from .models import FailureCreate


def create_failure(
    conn: sqlite3.Connection,
    failure: FailureCreate,
    *,
    config: Config | None = None,
    actor: str = "operator",
) -> str:
    failure.validate()
    if failure.category not in FAILURE_CATEGORIES:
        raise ValueError(f"invalid failure category: {failure.category}")
    if failure.resolution_strategy not in RESOLUTION_STRATEGIES:
        raise ValueError(f"invalid resolution strategy: {failure.resolution_strategy}")
    failure_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO failures
            (id, task_id, category, summary, root_cause, owner, resolution_strategy,
             created_followup_tasks, status, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            failure_id,
            failure.task_id,
            failure.category,
            failure.summary,
            failure.root_cause,
            failure.owner,
            failure.resolution_strategy,
            json.dumps(failure.created_followup_tasks),
            failure.status,
            now(),
        ),
    )
    if config is not None:
        record_event(
            conn,
            config,
            actor=actor,
            event_type="failure.created",
            target_type="failure",
            target_id=failure_id,
            metadata={
                "task_id": failure.task_id,
                "category": failure.category,
                "resolution_strategy": failure.resolution_strategy,
            },
        )
    return failure_id
