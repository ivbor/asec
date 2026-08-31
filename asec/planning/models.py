from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from asec.model_validation import require_choice, require_list, require_string_list, require_text
from asec.runtime.constants import ARCHITECTURE_DECISION_STATUSES, ARCHITECTURE_REVIEW_VERDICTS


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
    origin: str | None = None
    origin_id: str | None = None
    purpose: str | None = None
    metadata: dict[str, Any] = field(default_factory=dict)

    def validate(self) -> "InterviewTurnCreate":
        require_text(self.project_id, "project_id")
        require_text(self.question, "question")
        require_text(self.source, "source")
        if self.origin is not None:
            require_text(self.origin, "origin")
        if self.origin_id is not None:
            require_text(self.origin_id, "origin_id")
        if self.purpose is not None:
            require_text(self.purpose, "purpose")
        if not isinstance(self.metadata, dict):
            raise ValueError("metadata must be an object")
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
        require_string_list(self.api_boundaries, "api_boundaries")
        require_text(self.testing_strategy, "testing_strategy")
        require_string_list(self.security_assumptions, "security_assumptions")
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
                require_string_list(value, field_name)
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
        require_string_list(self.acceptance_criteria, "acceptance_criteria")
        require_string_list(self.test_expectations, "test_expectations")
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
        require_string_list(self.alternatives_considered, "alternatives_considered")
        require_text(self.owner, "owner")
        require_choice(
            self.status,
            "status",
            ARCHITECTURE_DECISION_STATUSES,
            message=f"invalid architecture decision status: {self.status}",
        )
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
        require_choice(
            self.verdict,
            "verdict",
            ARCHITECTURE_REVIEW_VERDICTS,
            message=f"invalid architecture review verdict: {self.verdict}",
        )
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
        require_string_list(self.responsibilities, "responsibilities")
        require_list(self.owned_paths, "owned_paths")
        require_string_list(self.interfaces, "interfaces")
        return self
