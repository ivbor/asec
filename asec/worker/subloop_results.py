from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from .execution_results import WorkerExecutionResult


@dataclass(frozen=True)
class WorkerSubloopAttemptExecutionResult:
    worker_subloop_id: str
    worker_attempt_id: str
    worker_execution: WorkerExecutionResult
    attempt_status: str

    def to_dict(self) -> dict[str, Any]:
        return {
            "worker_subloop_id": self.worker_subloop_id,
            "worker_attempt_id": self.worker_attempt_id,
            "worker_execution": self.worker_execution.to_dict(),
            "attempt_status": self.attempt_status,
        }


@dataclass(frozen=True)
class WorkerSubloopRunResult:
    worker_subloop_id: str
    status: str
    attempt_results: list[WorkerSubloopAttemptExecutionResult]
    review_ids: list[str]

    def to_dict(self) -> dict[str, Any]:
        return {
            "worker_subloop_id": self.worker_subloop_id,
            "status": self.status,
            "attempt_results": [result.to_dict() for result in self.attempt_results],
            "review_ids": self.review_ids,
        }


@dataclass(frozen=True)
class WorkerSubloopEscalationResult:
    worker_subloop_id: str
    status: str
    task_id: str
    project_id: str
    latest_attempt_id: str
    worker_run_id: str
    recommended_next_action: str
    recommended_operator_decision: str
    operator_decision_options: list[str]
    summary: str
    already_escalated: bool = False

    def to_dict(self) -> dict[str, Any]:
        return {
            "worker_subloop_id": self.worker_subloop_id,
            "status": self.status,
            "task_id": self.task_id,
            "project_id": self.project_id,
            "latest_attempt_id": self.latest_attempt_id,
            "worker_run_id": self.worker_run_id,
            "recommended_next_action": self.recommended_next_action,
            "recommended_operator_decision": self.recommended_operator_decision,
            "operator_decision_options": self.operator_decision_options,
            "summary": self.summary,
            "already_escalated": self.already_escalated,
        }

