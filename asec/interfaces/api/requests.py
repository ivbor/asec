from __future__ import annotations

from dataclasses import dataclass
from typing import Any

from asec.control.models import ProjectCreate, TaskCreate
from asec.planning.models import (
    ArchitectureDecisionCreate,
    ArchitecturePackageCreate,
    ArchitecturePackageRevisionCreate,
    ArchitectureReviewCreate,
    RequirementsUpdate,
    TeamBoundaryCreate,
)

from . import parsing
from .errors import InvalidRequest


@dataclass(frozen=True)
class ProjectCreateRequest:
    actor: str
    project: ProjectCreate

    @classmethod
    def from_body(cls, body: dict[str, Any]) -> "ProjectCreateRequest":
        return cls(
            actor=parsing.body_string(body, "actor") or "operator",
            project=ProjectCreate(
                name=parsing.required_body_string(body, "name"),
                description=parsing.required_body_string(body, "description"),
                repo_path=parsing.body_string(body, "repo_path") or ".",
                owner=parsing.body_string(body, "owner") or "operator",
                project_kind=parsing.body_string(body, "project_kind") or "implementation",
            ),
        )


@dataclass(frozen=True)
class TaskCreateRequest:
    actor: str
    task: TaskCreate

    @classmethod
    def from_body(cls, body: dict[str, Any]) -> "TaskCreateRequest":
        return cls(
            actor=parsing.body_string(body, "actor") or "operator",
            task=TaskCreate(
                project_id=parsing.required_body_string(body, "project_id"),
                title=parsing.required_body_string(body, "title"),
                goal=parsing.required_body_string(body, "goal"),
                owner_role=parsing.required_body_string(body, "owner_role"),
                owned_paths=parsing.body_list_required(body, "owned_paths"),
                acceptance_criteria=parsing.body_list_required(body, "acceptance_criteria"),
                sprint_id=parsing.body_string(body, "sprint_id"),
                dependencies=parsing.body_list(body, "dependencies"),
                allowed_tools=parsing.body_list(body, "allowed_tools"),
                required_capabilities=parsing.body_list(body, "required_capabilities"),
                test_expectations=parsing.body_list(body, "test_expectations"),
                max_attempts=parsing.body_int(body, "max_attempts") or 3,
            ),
        )


@dataclass(frozen=True)
class RequirementsUpdateRequest:
    actor: str
    update: RequirementsUpdate

    @classmethod
    def from_body(cls, project_id: str, body: dict[str, Any]) -> "RequirementsUpdateRequest":
        return cls(
            actor=parsing.body_string(body, "actor") or "operator",
            update=RequirementsUpdate(
                project_id=project_id,
                target_users=parsing.body_list(body, "target_users"),
                core_workflows=parsing.body_list(body, "core_workflows"),
                data_model_expectations=parsing.body_list(body, "data_model_expectations"),
                integrations=parsing.body_list(body, "integrations"),
                confirmed_requirements=parsing.body_list(body, "confirmed_requirements"),
                assumptions=parsing.body_list(body, "assumptions"),
                open_questions=parsing.body_list(body, "open_questions"),
                acceptance_criteria=parsing.body_list(body, "acceptance_criteria"),
                non_functional_requirements=parsing.body_list(body, "non_functional_requirements"),
                out_of_scope=parsing.body_list(body, "out_of_scope"),
            ),
        )


@dataclass(frozen=True)
class ArchitecturePackageRequest:
    actor: str
    package: ArchitecturePackageCreate

    @classmethod
    def from_body(cls, body: dict[str, Any]) -> "ArchitecturePackageRequest":
        return cls(
            actor=parsing.body_string(body, "actor") or "operator",
            package=ArchitecturePackageCreate(
                project_id=parsing.required_body_string(body, "project_id"),
                summary=parsing.required_body_string(body, "summary"),
                stack_direction=parsing.required_body_string(body, "stack_direction"),
                data_model_direction=parsing.required_body_string(body, "data_model_direction"),
                api_boundaries=parsing.body_list(body, "api_boundaries"),
                testing_strategy=parsing.required_body_string(body, "testing_strategy"),
                security_assumptions=parsing.body_list(body, "security_assumptions"),
                requirements_history_id=parsing.body_string(body, "requirements_history_id"),
                deployment_assumptions=parsing.body_list(body, "deployment_assumptions"),
                observability_assumptions=parsing.body_list(body, "observability_assumptions"),
                integration_list=parsing.body_list(body, "integration_list"),
            ),
        )


@dataclass(frozen=True)
class ArchitectureDecisionRequest:
    actor: str
    decision: ArchitectureDecisionCreate

    @classmethod
    def from_body(cls, body: dict[str, Any]) -> "ArchitectureDecisionRequest":
        return cls(
            actor=parsing.body_string(body, "actor") or "operator",
            decision=ArchitectureDecisionCreate(
                project_id=parsing.required_body_string(body, "project_id"),
                title=parsing.required_body_string(body, "title"),
                context=parsing.required_body_string(body, "context"),
                decision=parsing.required_body_string(body, "decision"),
                consequences=parsing.required_body_string(body, "consequences"),
                alternatives_considered=parsing.body_list(body, "alternatives_considered"),
                owner=parsing.body_string(body, "owner") or "architect",
                status=parsing.body_string(body, "status") or "proposed",
                supersedes=parsing.body_string(body, "supersedes"),
            ),
        )


@dataclass(frozen=True)
class ArchitectureRevisionRequest:
    actor: str
    revision: ArchitecturePackageRevisionCreate

    @classmethod
    def from_body(cls, body: dict[str, Any]) -> "ArchitectureRevisionRequest":
        return cls(
            actor=parsing.body_string(body, "actor") or "operator",
            revision=ArchitecturePackageRevisionCreate(
                architecture_package_id=parsing.required_body_string(body, "architecture_package_id"),
                supersedes_package_id=parsing.body_string(body, "supersedes_package_id"),
                requirements_history_id=parsing.body_string(body, "requirements_history_id"),
                approval_id=parsing.body_string(body, "approval_id"),
            ),
        )


@dataclass(frozen=True)
class ArchitectureRecordRequest:
    actor: str
    record: ArchitectureReviewCreate | TeamBoundaryCreate


def architecture_record_request(package_id: str, record_type: str, body: dict[str, Any]) -> ArchitectureRecordRequest:
    actor = parsing.body_string(body, "actor") or "operator"
    if record_type == "reviews":
        return ArchitectureRecordRequest(
            actor=actor,
            record=ArchitectureReviewCreate(
                architecture_package_id=package_id,
                reviewer_role=parsing.required_body_string(body, "reviewer_role"),
                verdict=parsing.required_body_string(body, "verdict"),
                findings=parsing.body_list(body, "findings"),
                required_changes=parsing.body_list(body, "required_changes"),
                risks=parsing.body_list(body, "risks"),
            ),
        )
    if record_type != "boundaries":
        raise InvalidRequest(f"unknown architecture record type: {record_type}")
    return ArchitectureRecordRequest(
        actor=actor,
        record=TeamBoundaryCreate(
            architecture_package_id=package_id,
            name=parsing.required_body_string(body, "name"),
            responsibilities=parsing.body_list(body, "responsibilities"),
            owned_paths=parsing.body_list(body, "owned_paths"),
            interfaces=parsing.body_list(body, "interfaces"),
            dependencies=parsing.body_list(body, "dependencies"),
            risks=parsing.body_list(body, "risks"),
        ),
    )


@dataclass(frozen=True)
class ExecutionRequest:
    project_id: str | None
    actor: str
    dispatch_workers: bool
    execute_planning_models: bool
    model_sandbox: str
    model: str | None
    model_timeout_seconds: float
    isolate_worktrees: bool
    max_workers: int
    max_tool_rounds: int
    enforce_tool_loop: bool
    async_worker_dispatch: bool
    background_async_worker_dispatch: bool
    interval_seconds: float = 30
    max_ticks: int | None = None

    @classmethod
    def from_body(cls, body: dict[str, Any], *, mode: str) -> "ExecutionRequest":
        project_id = parsing.body_string(body, "project_id")
        dispatch_workers = parsing.body_bool(body, "dispatch_workers")
        model_sandbox = parsing.body_string(body, "model_sandbox") or "danger-full-access"
        if model_sandbox not in {"read-only", "workspace-write", "danger-full-access"}:
            raise InvalidRequest("model_sandbox is invalid")
        isolate_worktrees = not parsing.body_bool(body, "no_worktree_isolation")
        if dispatch_workers and not project_id:
            raise InvalidRequest("worker dispatch requires project_id")
        if dispatch_workers and model_sandbox != "read-only" and not isolate_worktrees:
            raise InvalidRequest("worker dispatch requires worktree isolation when model_sandbox is not read-only")
        background = parsing.body_bool(body, "background_async_worker_dispatch")
        async_dispatch = parsing.body_bool(body, "async_worker_dispatch")
        sync_dispatch = parsing.body_bool(body, "sync_worker_dispatch")
        if sync_dispatch and async_dispatch:
            raise InvalidRequest("sync_worker_dispatch cannot be combined with async_worker_dispatch")
        if sync_dispatch and background:
            raise InvalidRequest("sync_worker_dispatch cannot be combined with background_async_worker_dispatch")
        if background and not dispatch_workers:
            raise InvalidRequest("background async worker dispatch requires dispatch_workers")
        max_ticks = parsing.body_int(body, "max_ticks")
        if mode == "run":
            max_ticks = parsing.required_body_int(body, "max_ticks")
            if max_ticks < 1:
                raise InvalidRequest("max_ticks must be at least 1")
            background = background or (dispatch_workers and not sync_dispatch)
            async_dispatch = async_dispatch or background
        elif mode == "run-job":
            if max_ticks is not None and max_ticks < 1:
                raise InvalidRequest("max_ticks must be at least 1")
            background = background or (dispatch_workers and not sync_dispatch)
            async_dispatch = async_dispatch or background
        elif background and not async_dispatch:
            raise InvalidRequest("background_async_worker_dispatch requires async_worker_dispatch")
        return cls(
            project_id=project_id,
            actor=parsing.body_string(body, "actor") or "orchestrator",
            dispatch_workers=dispatch_workers,
            execute_planning_models=parsing.body_bool(body, "execute_planning_models"),
            model_sandbox=model_sandbox,
            model=parsing.body_string(body, "model"),
            model_timeout_seconds=parsing.body_float(body, "model_timeout_seconds") or 300,
            isolate_worktrees=isolate_worktrees,
            max_workers=parsing.body_int(body, "max_workers") or 1,
            max_tool_rounds=parsing.body_int(body, "max_tool_rounds") or 3,
            enforce_tool_loop=not parsing.body_bool(body, "allow_direct_edits"),
            async_worker_dispatch=async_dispatch,
            background_async_worker_dispatch=background,
            interval_seconds=parsing.body_float(body, "interval_seconds") or 30,
            max_ticks=max_ticks,
        )
