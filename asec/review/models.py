from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from asec.model_validation import require_choice, require_string_list, require_text
from asec.runtime.constants import (
    CODE_AUDIT_VERDICTS,
    MERGE_READINESS_STATUSES,
    PHASE7_FAILURE_CLASSES,
    PHASE7_FAILURE_SEVERITIES,
    PHASE7_FAILURE_SOURCE_TYPES,
    PHASE7_RECOMMENDED_ACTIONS,
    POST_MERGE_VALIDATION_STATUSES,
    REVIEW_VERDICTS,
)


@dataclass(frozen=True)
class ReviewCreate:
    task_id: str
    reviewer_role: str
    verdict: str
    findings: list[str] = field(default_factory=list)
    required_changes: list[str] = field(default_factory=list)
    tests_reviewed: list[str] = field(default_factory=list)
    architecture_alignment: str | None = None

    def validate(self) -> "ReviewCreate":
        require_text(self.task_id, "task_id")
        require_text(self.reviewer_role, "reviewer_role")
        require_choice(self.verdict, "verdict", REVIEW_VERDICTS)
        require_string_list(self.findings, "findings", allow_empty=True)
        require_string_list(self.required_changes, "required_changes", allow_empty=True)
        require_string_list(self.tests_reviewed, "tests_reviewed", allow_empty=True)
        return self


@dataclass(frozen=True)
class FailureCreate:
    task_id: str
    category: str
    summary: str
    resolution_strategy: str
    root_cause: str | None = None
    owner: str | None = None
    created_followup_tasks: list[str] = field(default_factory=list)
    status: str = "open"

    def validate(self) -> "FailureCreate":
        require_text(self.task_id, "task_id")
        require_text(self.category, "category")
        require_text(self.summary, "summary")
        require_text(self.resolution_strategy, "resolution_strategy")
        require_string_list(self.created_followup_tasks, "created_followup_tasks", allow_empty=True)
        return self


@dataclass(frozen=True)
class MergeReadinessCreate:
    worker_run_id: str
    engineering_review_id: str
    operator_decision_id: str
    status: str = "pending"
    blocking_reasons: list[str] = field(default_factory=list)
    checks: dict[str, Any] = field(default_factory=dict)
    required_test_evidence: list[str] = field(default_factory=list)
    ownership_review: dict[str, Any] = field(default_factory=dict)
    tool_failure_review: dict[str, Any] = field(default_factory=dict)
    conflict_review: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "MergeReadinessCreate":
        require_text(self.worker_run_id, "worker_run_id")
        require_text(self.engineering_review_id, "engineering_review_id")
        require_text(self.operator_decision_id, "operator_decision_id")
        require_choice(
            self.status,
            "status",
            MERGE_READINESS_STATUSES,
            message=f"invalid merge readiness status: {self.status}",
        )
        require_string_list(self.blocking_reasons, "blocking_reasons", allow_empty=True)
        return self


@dataclass(frozen=True)
class FailureReportCreate:
    project_id: str
    task_id: str
    source_type: str
    failure_class: str
    severity: str
    summary: str
    recommended_action: str
    worker_run_id: str | None = None
    merge_readiness_check_id: str | None = None
    root_cause: str | None = None
    evidence_refs: list[str] = field(default_factory=list)
    operator_attention_required: list[str] = field(default_factory=list)
    metadata: dict[str, Any] = field(default_factory=dict)
    status: str = "open"

    def validate(self) -> "FailureReportCreate":
        require_text(self.project_id, "project_id")
        require_text(self.task_id, "task_id")
        require_choice(self.source_type, "source_type", PHASE7_FAILURE_SOURCE_TYPES)
        require_choice(
            self.failure_class,
            "failure_class",
            PHASE7_FAILURE_CLASSES,
            message=f"invalid failure class: {self.failure_class}",
        )
        require_choice(self.severity, "severity", PHASE7_FAILURE_SEVERITIES)
        require_text(self.summary, "summary")
        require_choice(
            self.recommended_action,
            "recommended_action",
            PHASE7_RECOMMENDED_ACTIONS,
            message=f"invalid recommended action: {self.recommended_action}",
        )
        require_text(self.status, "status")
        require_string_list(self.evidence_refs, "evidence_refs", allow_empty=True)
        require_string_list(self.operator_attention_required, "operator_attention_required", allow_empty=True)
        if self.worker_run_id is not None:
            require_text(self.worker_run_id, "worker_run_id")
        if self.merge_readiness_check_id is not None:
            require_text(self.merge_readiness_check_id, "merge_readiness_check_id")
        return self


@dataclass(frozen=True)
class PostMergeValidationCreate:
    merge_readiness_check_id: str
    status: str
    commands_run: list[str] = field(default_factory=list)
    failures: list[str] = field(default_factory=list)
    artifact_refs: list[str] = field(default_factory=list)
    commit_ref: str | None = None
    follow_up_recommendation: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "PostMergeValidationCreate":
        require_text(self.merge_readiness_check_id, "merge_readiness_check_id")
        require_choice(
            self.status,
            "status",
            POST_MERGE_VALIDATION_STATUSES,
            message=f"invalid post-merge validation status: {self.status}",
        )
        if self.status == "passed":
            require_string_list(self.commands_run, "commands_run")
        if self.status in {"failed", "blocked"}:
            require_string_list(self.failures, "failures")
        require_string_list(self.artifact_refs, "artifact_refs", allow_empty=True)
        return self


@dataclass(frozen=True)
class CodeAuditCreate:
    project_id: str
    reviewer_role: str
    verdict: str
    trigger_id: str | None = None
    summary: str | None = None
    findings: list[dict[str, Any]] = field(default_factory=list)
    recommendations: list[str] = field(default_factory=list)
    follow_up_proposals: list[dict[str, Any]] = field(default_factory=list)
    changed_files_reviewed: list[str] = field(default_factory=list)
    worker_run_ids_reviewed: list[str] = field(default_factory=list)
    notes: str | None = None

    def validate(self) -> "CodeAuditCreate":
        require_text(self.project_id, "project_id")
        require_text(self.reviewer_role, "reviewer_role")
        require_choice(self.verdict, "verdict", CODE_AUDIT_VERDICTS)
        if self.trigger_id is not None:
            require_text(self.trigger_id, "trigger_id")
        if self.verdict != "no_action_needed" and not self.findings and not self.recommendations:
            raise ValueError("code audit with findings must include findings or recommendations")
        return self
