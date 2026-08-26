from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from ..runtime.constants import FAILURE_CATEGORIES, RESOLUTION_STRATEGIES
from asec.review.models import FailureCreate
from .storage.repositories.failures import insert_failure


def create_failure(
    conn: DatabaseConnection,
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
    insert_failure(
        conn,
        failure_id=failure_id,
        task_id=failure.task_id,
        category=failure.category,
        summary=failure.summary,
        root_cause=failure.root_cause,
        owner=failure.owner,
        resolution_strategy=failure.resolution_strategy,
        created_followup_tasks_json=json.dumps(failure.created_followup_tasks),
        status=failure.status,
        created_at=now(),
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
