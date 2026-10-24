from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from asec.model_validation import require_choice, require_string_list, require_text
from asec.runtime.constants import REVIEW_VERDICTS


@dataclass(frozen=True)
class WorkerRunCreate:
    task_id: str
    plan: str | dict[str, Any] | list[Any] | None = None
    started_by: str = "operator"
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "WorkerRunCreate":
        require_text(self.task_id, "task_id")
        require_text(self.started_by, "started_by")
        return self


@dataclass(frozen=True)
class WorkerResultCreate:
    worker_run_id: str
    changed_files: list[str] = field(default_factory=list)
    diff: str | None = None
    tool_request_ids: list[str] = field(default_factory=list)
    tests_run: list[str] = field(default_factory=list)
    test_status: str = "not_run"
    failures: list[str] = field(default_factory=list)
    failure_records: list[dict[str, Any]] = field(default_factory=list)
    acceptance_criteria_coverage: list[str] = field(default_factory=list)
    validation_obligations: list[dict[str, Any]] = field(default_factory=list)
    deliverables: list[dict[str, Any]] = field(default_factory=list)
    path_expansion_requests: list[dict[str, Any]] = field(default_factory=list)
    notes: str | None = None
    blocker_report: dict[str, Any] | None = None
    structured_report: dict[str, Any] = field(default_factory=dict)
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "WorkerResultCreate":
        require_text(self.worker_run_id, "worker_run_id")
        require_choice(self.test_status, "test_status", {"not_run", "not_applicable", "passed", "failed", "blocked"})
        require_string_list(self.changed_files, "changed_files", allow_empty=True)
        require_string_list(self.tool_request_ids, "tool_request_ids", allow_empty=True)
        require_string_list(self.tests_run, "tests_run", allow_empty=True)
        require_string_list(self.failures, "failures", allow_empty=True)
        require_string_list(self.acceptance_criteria_coverage, "acceptance_criteria_coverage", allow_empty=True)
        for index, failure in enumerate(self.failure_records):
            if not isinstance(failure, dict):
                raise ValueError(f"failure_records[{index}] must be an object")
        for index, deliverable in enumerate(self.deliverables):
            if not isinstance(deliverable, dict):
                raise ValueError(f"deliverables[{index}] must be an object")
        for index, obligation in enumerate(self.validation_obligations):
            if not isinstance(obligation, dict):
                raise ValueError(f"validation_obligations[{index}] must be an object")
        for index, request in enumerate(self.path_expansion_requests):
            if not isinstance(request, dict):
                raise ValueError(f"path_expansion_requests[{index}] must be an object")
        if self.blocker_report is not None and not isinstance(self.blocker_report, dict):
            raise ValueError("blocker_report must be an object")
        if not isinstance(self.structured_report, dict):
            raise ValueError("structured_report must be an object")
        if not isinstance(self.metadata, dict):
            raise ValueError("metadata must be an object")
        return self


@dataclass(frozen=True)
class WorkerReviewCreate:
    worker_run_id: str
    verdict: str
    findings: list[str] = field(default_factory=list)
    required_changes: list[str] = field(default_factory=list)
    tests_reviewed: list[str] = field(default_factory=list)
    architecture_alignment: str | None = None
    reviewer_role: str = "engineering_lead"
    policy_outcome: dict[str, Any] | None = None

    def validate(self) -> "WorkerReviewCreate":
        require_text(self.worker_run_id, "worker_run_id")
        require_text(self.reviewer_role, "reviewer_role")
        require_choice(self.verdict, "verdict", REVIEW_VERDICTS)
        require_string_list(self.findings, "findings", allow_empty=True)
        require_string_list(self.required_changes, "required_changes", allow_empty=True)
        require_string_list(self.tests_reviewed, "tests_reviewed", allow_empty=True)
        if self.policy_outcome is not None and not isinstance(self.policy_outcome, dict):
            raise ValueError("policy_outcome must be an object")
        return self


@dataclass(frozen=True)
class WorkerDecisionCreate:
    worker_run_id: str
    decision: str
    actor: str
    reason: str | None = None

    def validate(self) -> "WorkerDecisionCreate":
        require_text(self.worker_run_id, "worker_run_id")
        require_text(self.decision, "decision")
        require_text(self.actor, "actor")
        if self.decision not in {"accept", "request_changes", "reject"}:
            raise ValueError("decision must be accept, request_changes, or reject")
        if self.decision in {"request_changes", "reject"}:
            require_text(self.reason or "", "reason")
        return self
