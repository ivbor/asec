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
