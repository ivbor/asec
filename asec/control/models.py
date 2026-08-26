from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any

from asec.model_validation import require_list, require_text


@dataclass(frozen=True)
class ProjectCreate:
    name: str
    description: str
    repo_path: str
    owner: str = "operator"
    project_kind: str = "implementation"

    def validate(self) -> "ProjectCreate":
        require_text(self.name, "name")
        require_text(self.description, "description")
        require_text(self.repo_path, "repo_path")
        if self.project_kind not in {"implementation", "product_validation"}:
            raise ValueError("project_kind must be implementation or product_validation")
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
class CapabilityCheckReportCreate:
    sprint_plan_id: str
    waived_capabilities: list[str] = field(default_factory=list)

    def validate(self) -> "CapabilityCheckReportCreate":
        require_text(self.sprint_plan_id, "sprint_plan_id")
        return self
