from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
from dataclasses import dataclass, field

from asec.runtime.config import Config
from asec.control.workflow_gates import resolve_workflow_gates_for_target

from .sprint_plans import approve_sprint_plan
from .sprint_tasks import promote_sprint_task_candidates


@dataclass(frozen=True)
class SprintApprovalFlowResult:
    sprint_plan_id: str
    approval_changed: bool
    task_ids: list[str] = field(default_factory=list)

    def to_dict(self) -> dict[str, object]:
        return {
            "sprint_plan_id": self.sprint_plan_id,
            "approval_changed": self.approval_changed,
            "task_ids": self.task_ids,
        }


def approve_sprint_for_execution(
    conn: DatabaseConnection,
    config: Config,
    sprint_plan_id: str,
    *,
    actor: str = "operator",
    reason: str | None = None,
) -> SprintApprovalFlowResult:
    approval_changed = approve_sprint_plan(
        conn,
        config,
        sprint_plan_id,
        actor=actor,
        reason=reason,
    )
    task_ids = promote_sprint_task_candidates(
        conn,
        config,
        sprint_plan_id,
        actor=actor,
    )
    resolve_workflow_gates_for_target(
        conn,
        config,
        target_type="sprint_plan",
        target_id=sprint_plan_id,
        resolved_by=actor,
        resolution="approved_for_execution",
    )
    return SprintApprovalFlowResult(
        sprint_plan_id=sprint_plan_id,
        approval_changed=approval_changed,
        task_ids=task_ids,
    )
