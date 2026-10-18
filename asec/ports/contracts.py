from __future__ import annotations

from collections.abc import Iterable, Mapping, Sequence
from contextlib import AbstractContextManager
from dataclasses import dataclass, field
from datetime import datetime
from pathlib import Path
from typing import Protocol, runtime_checkable

JsonValue = None | bool | int | float | str | list["JsonValue"] | dict[str, "JsonValue"]
JsonObject = dict[str, JsonValue]


@runtime_checkable
class StateTransaction(Protocol):
    """Transactional state boundary used by application services."""

    def commit(self) -> None: ...

    def rollback(self) -> None: ...


@runtime_checkable
class StateStore(Protocol):
    """Persistent ASEC state store independent of a concrete DBMS."""

    def transaction(self) -> AbstractContextManager[StateTransaction]: ...

    def fetch_one(self, collection: str, key: str) -> JsonObject | None: ...

    def fetch_many(self, collection: str, *, filters: Mapping[str, JsonValue] | None = None) -> list[JsonObject]: ...

    def put(self, collection: str, key: str, value: Mapping[str, JsonValue]) -> None: ...


@runtime_checkable
class ArtifactStore(Protocol):
    """Content-addressable or id-addressable artifact storage."""

    def read(self, artifact_id: str) -> bytes: ...

    def write(self, *, kind: str, content: bytes, metadata: Mapping[str, JsonValue] | None = None) -> str: ...


@dataclass(frozen=True)
class ApprovalDecision:
    target_type: str
    target_id: str
    decision: str
    actor: str
    project_id: str | None = None
    task_id: str | None = None
    reason: str | None = None
    metadata: JsonObject = field(default_factory=dict)


@runtime_checkable
class ApprovalManager(Protocol):
    """Records operator decisions without exposing approval storage internals."""

    def record(self, approval: ApprovalDecision) -> JsonObject: ...


@dataclass(frozen=True)
class ToolExecutionRequest:
    tool_name: str
    arguments: JsonObject = field(default_factory=dict)
    working_directory: Path | None = None
    environment: Mapping[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class ToolExecutionResult:
    exit_code: int
    stdout: str = ""
    stderr: str = ""
    error_class: str = "none"
    metadata: JsonObject = field(default_factory=dict)


@dataclass(frozen=True)
class TaskImplementationSpec:
    project_id: str
    title: str
    goal: str
    owned_paths: list[str]
    acceptance_criteria: list[str]
    owner_role: str = "tooling_engineer"
    allowed_tools: list[str] = field(default_factory=list)
    required_capabilities: list[str] = field(default_factory=list)
    test_expectations: list[str] = field(default_factory=list)
    source_artifact_id: str | None = None
    metadata: JsonObject = field(default_factory=dict)


@runtime_checkable
class TaskManager(Protocol):
    """Creates supervised ASEC tasks without exposing DB-specific repositories."""

    def create_implementation_task(self, spec: TaskImplementationSpec, *, actor: str = "operator") -> str: ...


@runtime_checkable
class ToolExecutor(Protocol):
    """Executes supervised tools without coupling services to shell or MCP transports."""

    async def execute(self, request: ToolExecutionRequest) -> ToolExecutionResult: ...


@runtime_checkable
class ModelPort(Protocol):
    """Model invocation boundary for workers, reviewers, and planning roles."""

    async def complete(
        self,
        *,
        role: str,
        prompt: str,
        system_prompt: str | None = None,
        metadata: Mapping[str, JsonValue] | None = None,
    ) -> JsonObject: ...


@dataclass(frozen=True)
class WorkspaceHandle:
    root: Path
    metadata: JsonObject = field(default_factory=dict)


@runtime_checkable
class WorkspaceProvider(Protocol):
    """Provides target workspaces or isolated worktrees for execution."""

    def open(self, project_id: str, *, task_id: str | None = None, writable: bool = False) -> WorkspaceHandle: ...


@runtime_checkable
class ContextIndexer(Protocol):
    """Indexes and retrieves context without binding services to a scanner implementation."""

    def assemble(self, *, project_id: str, task_id: str, paths: Sequence[str] = ()) -> JsonObject: ...

    def query(self, *, bundle_id: str, kind: str, query: str | None = None, limit: int = 50) -> JsonObject: ...


@dataclass(frozen=True)
class LockHandle:
    name: str
    token: str
    metadata: JsonObject = field(default_factory=dict)


@runtime_checkable
class LockManager(Protocol):
    """Non-blocking lock boundary for dispatch and tool execution coordination."""

    def try_acquire(self, name: str, *, owner: str, ttl_seconds: int | None = None) -> LockHandle | None: ...

    def release(self, handle: LockHandle) -> None: ...


@runtime_checkable
class EventSink(Protocol):
    """Receives audit and observability events from application services."""

    def emit(self, *, event_type: str, target_type: str, target_id: str, metadata: Mapping[str, JsonValue] | None = None) -> None: ...


@runtime_checkable
class Clock(Protocol):
    def now(self) -> datetime: ...


@runtime_checkable
class IdGenerator(Protocol):
    def new_id(self, prefix: str | None = None) -> str: ...


@runtime_checkable
class BundleCodec(Protocol):
    """Portable import/export boundary for ASEC state bundles."""

    def export_bundle(self, *, project_id: str, collections: Iterable[str] = ()) -> bytes: ...

    def import_bundle(self, content: bytes, *, mode: str = "validate") -> JsonObject: ...
