from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


def require_text(value: str, field_name: str) -> str:
    if not value or not value.strip():
        raise ValueError(f"{field_name} is required")
    return value.strip()


def require_list(values: list[str], field_name: str) -> list[str]:
    if not values:
        raise ValueError(f"{field_name} must not be empty")
    return values


@dataclass(frozen=True)
class ProjectCreate:
    name: str
    description: str
    repo_path: str
    owner: str = "operator"

    def validate(self) -> "ProjectCreate":
        require_text(self.name, "name")
        require_text(self.description, "description")
        require_text(self.repo_path, "repo_path")
        return self


@dataclass(frozen=True)
class TaskCreate:
    project_id: str
    title: str
    goal: str
    owner_role: str
    owned_paths: list[str]
    acceptance_criteria: list[str]
    sprint_id: str | None = None
    dependencies: list[str] = field(default_factory=list)
    allowed_tools: list[str] = field(default_factory=list)
    required_capabilities: list[str] = field(default_factory=list)
    test_expectations: list[str] = field(default_factory=list)
    max_attempts: int = 3

    def validate(self) -> "TaskCreate":
        require_text(self.project_id, "project_id")
        require_text(self.title, "title")
        require_text(self.goal, "goal")
        require_text(self.owner_role, "owner_role")
        require_list(self.owned_paths, "owned_paths")
        require_list(self.acceptance_criteria, "acceptance_criteria")
        if self.max_attempts < 1:
            raise ValueError("max_attempts must be at least 1")
        return self


@dataclass(frozen=True)
class ToolRequestCreate:
    requesting_agent: str
    tool_name: str
    arguments: dict[str, Any]
    working_directory: str
    project_id: str | None = None
    task_id: str | None = None

    def validate(self) -> "ToolRequestCreate":
        require_text(self.requesting_agent, "requesting_agent")
        require_text(self.tool_name, "tool_name")
        require_text(self.working_directory, "working_directory")
        return self


@dataclass(frozen=True)
class ApprovalCreate:
    target_type: str
    target_id: str
    decision: str
    actor: str
    project_id: str | None = None
    task_id: str | None = None
    reason: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "ApprovalCreate":
        require_text(self.target_type, "target_type")
        require_text(self.target_id, "target_id")
        require_text(self.decision, "decision")
        require_text(self.actor, "actor")
        if self.decision not in {"approved", "rejected"}:
            raise ValueError("decision must be approved or rejected")
        return self


@dataclass(frozen=True)
class RequirementsUpdate:
    project_id: str
    target_users: list[str] = field(default_factory=list)
    core_workflows: list[str] = field(default_factory=list)
    data_model_expectations: list[str] = field(default_factory=list)
    integrations: list[str] = field(default_factory=list)
    confirmed_requirements: list[str] = field(default_factory=list)
    assumptions: list[str] = field(default_factory=list)
    open_questions: list[str] = field(default_factory=list)
    acceptance_criteria: list[str] = field(default_factory=list)
    non_functional_requirements: list[str] = field(default_factory=list)
    out_of_scope: list[str] = field(default_factory=list)

    def validate(self) -> "RequirementsUpdate":
        require_text(self.project_id, "project_id")
        return self


@dataclass(frozen=True)
class InterviewTurnCreate:
    project_id: str
    question: str
    answer: str | None = None
    source: str = "pm"

    def validate(self) -> "InterviewTurnCreate":
        require_text(self.project_id, "project_id")
        require_text(self.question, "question")
        require_text(self.source, "source")
        return self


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
        require_text(self.verdict, "verdict")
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
        return self


@dataclass(frozen=True)
class ModelInvocationResultCreate:
    role: str
    exit_code: int
    error_class: str
    retryable: bool
    resolution_strategy: str
    prompt: str | dict[str, Any] | list[Any] | None = None
    output: str | dict[str, Any] | list[Any] | None = None
    stderr: str | dict[str, Any] | list[Any] | None = None
    project_id: str | None = None
    task_id: str | None = None
    prompt_definition_id: str | None = None
    model: str | None = None
    provider_error_code: str | None = None
    token_usage: dict[str, int] | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "ModelInvocationResultCreate":
        require_text(self.role, "role")
        require_text(self.error_class, "error_class")
        require_text(self.resolution_strategy, "resolution_strategy")
        if self.exit_code < 0:
            raise ValueError("exit_code must be non-negative")
        return self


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
    tool_request_ids: list[str] = field(default_factory=list)
    tests_run: list[str] = field(default_factory=list)
    test_status: str = "not_run"
    failures: list[str] = field(default_factory=list)
    acceptance_criteria_coverage: list[str] = field(default_factory=list)
    notes: str | None = None

    def validate(self) -> "WorkerResultCreate":
        require_text(self.worker_run_id, "worker_run_id")
        if self.test_status not in {"not_run", "passed", "failed", "blocked"}:
            raise ValueError("test_status must be not_run, passed, failed, or blocked")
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

    def validate(self) -> "WorkerReviewCreate":
        require_text(self.worker_run_id, "worker_run_id")
        require_text(self.reviewer_role, "reviewer_role")
        require_text(self.verdict, "verdict")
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
        require_text(self.status, "status")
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
        require_text(self.source_type, "source_type")
        require_text(self.failure_class, "failure_class")
        require_text(self.severity, "severity")
        require_text(self.summary, "summary")
        require_text(self.recommended_action, "recommended_action")
        require_text(self.status, "status")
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
        require_text(self.status, "status")
        if self.status == "passed":
            require_list(self.commands_run, "commands_run")
        if self.status in {"failed", "blocked"}:
            require_list(self.failures, "failures")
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
        require_text(self.verdict, "verdict")
        if self.verdict not in {"no_action_needed", "findings", "follow_up_recommended", "blocked"}:
            raise ValueError("verdict must be no_action_needed, findings, follow_up_recommended, or blocked")
        if self.trigger_id is not None:
            require_text(self.trigger_id, "trigger_id")
        if self.verdict != "no_action_needed" and not self.findings and not self.recommendations:
            raise ValueError("code audit with findings must include findings or recommendations")
        return self


@dataclass(frozen=True)
class ArchitecturePackageCreate:
    project_id: str
    summary: str
    stack_direction: str
    data_model_direction: str
    api_boundaries: list[str]
    testing_strategy: str
    security_assumptions: list[str]
    requirements_history_id: str | None = None
    deployment_assumptions: list[str] = field(default_factory=list)
    observability_assumptions: list[str] = field(default_factory=list)
    integration_list: list[str] = field(default_factory=list)

    def validate(self) -> "ArchitecturePackageCreate":
        require_text(self.project_id, "project_id")
        require_text(self.summary, "summary")
        require_text(self.stack_direction, "stack_direction")
        require_text(self.data_model_direction, "data_model_direction")
        require_list(self.api_boundaries, "api_boundaries")
        require_text(self.testing_strategy, "testing_strategy")
        require_list(self.security_assumptions, "security_assumptions")
        return self


@dataclass(frozen=True)
class ArchitecturePackageUpdate:
    package_id: str
    summary: str | None = None
    stack_direction: str | None = None
    data_model_direction: str | None = None
    api_boundaries: list[str] | None = None
    testing_strategy: str | None = None
    deployment_assumptions: list[str] | None = None
    security_assumptions: list[str] | None = None
    observability_assumptions: list[str] | None = None
    integration_list: list[str] | None = None

    def validate(self) -> "ArchitecturePackageUpdate":
        require_text(self.package_id, "package_id")
        for field_name in [
            "summary",
            "stack_direction",
            "data_model_direction",
            "testing_strategy",
        ]:
            value = getattr(self, field_name)
            if value is not None:
                require_text(value, field_name)
        for field_name in ["api_boundaries", "security_assumptions"]:
            value = getattr(self, field_name)
            if value is not None:
                require_list(value, field_name)
        return self


@dataclass(frozen=True)
class ArchitecturePackageRevisionCreate:
    architecture_package_id: str
    supersedes_package_id: str | None = None
    requirements_history_id: str | None = None
    approval_id: str | None = None

    def validate(self) -> "ArchitecturePackageRevisionCreate":
        require_text(self.architecture_package_id, "architecture_package_id")
        return self


@dataclass(frozen=True)
class SprintPlanCreate:
    project_id: str
    architecture_package_id: str
    architecture_revision_id: str
    number: int
    goal: str
    capacity_budget: str | None = None
    token_budget: int | None = None
    task_candidate_ids: list[str] = field(default_factory=list)

    def validate(self) -> "SprintPlanCreate":
        require_text(self.project_id, "project_id")
        require_text(self.architecture_package_id, "architecture_package_id")
        require_text(self.architecture_revision_id, "architecture_revision_id")
        require_text(self.goal, "goal")
        if self.number < 1:
            raise ValueError("number must be at least 1")
        if self.token_budget is not None and self.token_budget < 1:
            raise ValueError("token_budget must be at least 1")
        return self


@dataclass(frozen=True)
class SprintTaskCandidateCreate:
    sprint_plan_id: str
    project_id: str
    title: str
    goal: str
    owner_role: str
    owned_paths: list[str]
    acceptance_criteria: list[str]
    test_expectations: list[str]
    team_boundary_id: str | None = None
    dependencies: list[str] = field(default_factory=list)
    required_capabilities: list[str] = field(default_factory=list)
    risk_notes: list[str] = field(default_factory=list)

    def validate(self) -> "SprintTaskCandidateCreate":
        require_text(self.sprint_plan_id, "sprint_plan_id")
        require_text(self.project_id, "project_id")
        require_text(self.title, "title")
        require_text(self.goal, "goal")
        require_text(self.owner_role, "owner_role")
        require_list(self.owned_paths, "owned_paths")
        require_list(self.acceptance_criteria, "acceptance_criteria")
        require_list(self.test_expectations, "test_expectations")
        return self


@dataclass(frozen=True)
class CapabilityCheckReportCreate:
    sprint_plan_id: str
    waived_capabilities: list[str] = field(default_factory=list)

    def validate(self) -> "CapabilityCheckReportCreate":
        require_text(self.sprint_plan_id, "sprint_plan_id")
        return self


@dataclass(frozen=True)
class ArchitectureDecisionCreate:
    project_id: str
    title: str
    context: str
    decision: str
    consequences: str
    alternatives_considered: list[str]
    owner: str = "architect"
    status: str = "proposed"
    supersedes: str | None = None

    def validate(self) -> "ArchitectureDecisionCreate":
        require_text(self.project_id, "project_id")
        require_text(self.title, "title")
        require_text(self.context, "context")
        require_text(self.decision, "decision")
        require_text(self.consequences, "consequences")
        require_list(self.alternatives_considered, "alternatives_considered")
        require_text(self.owner, "owner")
        require_text(self.status, "status")
        return self


@dataclass(frozen=True)
class ArchitectureReviewCreate:
    architecture_package_id: str
    reviewer_role: str
    verdict: str
    findings: list[str] = field(default_factory=list)
    required_changes: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)

    def validate(self) -> "ArchitectureReviewCreate":
        require_text(self.architecture_package_id, "architecture_package_id")
        require_text(self.reviewer_role, "reviewer_role")
        require_text(self.verdict, "verdict")
        return self


@dataclass(frozen=True)
class TeamBoundaryCreate:
    architecture_package_id: str
    name: str
    responsibilities: list[str]
    owned_paths: list[str]
    interfaces: list[str]
    dependencies: list[str] = field(default_factory=list)
    risks: list[str] = field(default_factory=list)

    def validate(self) -> "TeamBoundaryCreate":
        require_text(self.architecture_package_id, "architecture_package_id")
        require_text(self.name, "name")
        require_list(self.responsibilities, "responsibilities")
        require_list(self.owned_paths, "owned_paths")
        require_list(self.interfaces, "interfaces")
        return self
