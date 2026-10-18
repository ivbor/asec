from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from asec.worker.dispatch_results import WorkerDispatchResult


@dataclass(frozen=True)
class MainTickActionResult:
    action_type: str
    target_type: str
    target_id: str
    status: str
    summary: str
    metadata: dict[str, Any] = field(default_factory=dict)


@dataclass(frozen=True)
class MainTickResult:
    project_id: str | None
    actions: list[MainTickActionResult]
    dispatch_result: WorkerDispatchResult | None = None

    def to_dict(self) -> dict[str, Any]:
        return {
            "project_id": self.project_id,
            "actions": [action.__dict__ for action in self.actions],
            "dispatch_result": self.dispatch_result.to_dict() if self.dispatch_result is not None else None,
        }


@dataclass(frozen=True)
class MainTickStatus:
    project_id: str | None
    code_maps_needing_scan: int
    planned_tasks: int
    planned_tasks_without_context: int
    ready_tasks: int
    worker_results_needing_review: int
    accepted_worker_runs: int
    pending_code_audit_triggers: int
    queued_async_dispatch_jobs: int
    running_async_dispatch_jobs: int
    completed_async_dispatch_jobs: int
    failed_async_dispatch_jobs: int
    product_validation: dict[str, Any] | None = None

    def to_dict(self) -> dict[str, Any]:
        return self.__dict__.copy()
