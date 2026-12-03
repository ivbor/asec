from __future__ import annotations

from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import TypeVar

from asec.ports import (
    ApprovalDecision,
    ApprovalManager,
    ArtifactStore,
    BundleCodec,
    Clock,
    ContextIndexer,
    EventSink,
    IdGenerator,
    LockHandle,
    LockManager,
    ModelPort,
    StateStore,
    TaskImplementationSpec,
    TaskManager,
    ToolExecutionRequest,
    ToolExecutionResult,
    ToolExecutor,
    WorkspaceHandle,
    WorkspaceProvider,
)
from asec.ports.contracts import JsonObject, JsonValue

T = TypeVar("T")


@dataclass(frozen=True)
class AsecPorts:
    """Concrete capabilities required by importable application services.

    Adapters for CLI, MCP, HTTP, or A2A should construct this object and call
    application services instead of importing database, shell, or graph internals
    directly.
    """

    state: StateStore
    artifacts: ArtifactStore
    models: ModelPort
    tools: ToolExecutor
    workspaces: WorkspaceProvider
    context: ContextIndexer
    locks: LockManager
    events: EventSink
    clock: Clock
    ids: IdGenerator
    approvals: ApprovalManager | None = None
    tasks: TaskManager | None = None
    bundles: BundleCodec | None = None
    cases: Any | None = None


@dataclass(frozen=True)
class AsecApplication:
    """Stable importable boundary for ASEC orchestration use cases.

    This first slice intentionally exposes small dependency-mediated operations.
    Existing runtime functions can be lifted behind this class incrementally, and
    MCP/A2A transports can call this layer without depending on a DB backend.
    """

    ports: AsecPorts

    def new_id(self, prefix: str | None = None) -> str:
        return self.ports.ids.new_id(prefix)

    def now(self):
        return self.ports.clock.now()

    def emit_event(
        self,
        *,
        event_type: str,
        target_type: str,
        target_id: str,
        metadata: Mapping[str, JsonValue] | None = None,
    ) -> None:
        self.ports.events.emit(
            event_type=event_type,
            target_type=target_type,
            target_id=target_id,
            metadata=metadata,
        )

    def with_transaction(self, operation: Callable[[], T]) -> T:
        with self.ports.state.transaction() as transaction:
            try:
                result = operation()
            except Exception:
                transaction.rollback()
                raise
            transaction.commit()
            return result

    def fetch_state(self, collection: str, key: str) -> JsonObject | None:
        return self.ports.state.fetch_one(collection, key)

    def put_state(self, collection: str, key: str, value: Mapping[str, JsonValue]) -> None:
        self.ports.state.put(collection, key, value)

    def read_artifact(self, artifact_id: str) -> bytes:
        return self.ports.artifacts.read(artifact_id)

    def write_artifact(
        self,
        *,
        kind: str,
        content: bytes,
        metadata: Mapping[str, JsonValue] | None = None,
    ) -> str:
        return self.ports.artifacts.write(kind=kind, content=content, metadata=metadata)

    async def execute_tool(self, request: ToolExecutionRequest) -> ToolExecutionResult:
        return await self.ports.tools.execute(request)

    def record_approval(self, approval: ApprovalDecision) -> JsonObject:
        if self.ports.approvals is None:
            raise RuntimeError("no approval manager configured for this ASEC application boundary")
        return self.ports.approvals.record(approval)

    def create_implementation_task(self, spec: TaskImplementationSpec, *, actor: str = "operator") -> str:
        if self.ports.tasks is None:
            raise RuntimeError("no task manager configured for this ASEC application boundary")
        return self.ports.tasks.create_implementation_task(spec, actor=actor)

    def get_case_projection(self, task_id: str) -> JsonObject:
        if self.ports.cases is None:
            raise RuntimeError("no serial-case projection capability configured for this application boundary")
        return self.ports.cases.projection(task_id)

    def validate_case_choice(self, *, task_id: str, choice_id: str, reason: str = "") -> JsonObject:
        if self.ports.cases is None:
            raise RuntimeError("no serial-case projection capability configured for this application boundary")
        return self.ports.cases.validate_choice(task_id=task_id, choice_id=choice_id, reason=reason)

    def stop_case(self, *, task_id: str, reason: str, actor: str = "operator") -> JsonObject:
        if self.ports.cases is None:
            raise RuntimeError("no serial-case projection capability configured for this application boundary")
        return self.ports.cases.stop(task_id=task_id, reason=reason, actor=actor)

    async def execute_case_choice(
        self,
        *,
        task_id: str,
        choice_id: str,
        client: Any = None,
        max_tool_rounds: int = 3,
    ) -> JsonObject:
        if self.ports.cases is None:
            raise RuntimeError("no serial-case projection capability configured for this application boundary")
        with self.ports.state.transaction() as transaction:
            try:
                result = await self.ports.cases.execute_choice(
                    task_id=task_id,
                    choice_id=choice_id,
                    client=client,
                    max_tool_rounds=max_tool_rounds,
                )
            except Exception:
                transaction.rollback()
                raise
            transaction.commit()
            return result

    def export_bundle(self, *, project_id: str, collections: tuple[str, ...] | list[str] = ()) -> bytes:
        if self.ports.bundles is None:
            raise RuntimeError("no bundle codec configured for this ASEC application boundary")
        return self.ports.bundles.export_bundle(project_id=project_id, collections=collections)

    def import_bundle(self, content: bytes, *, mode: str = "validate") -> JsonObject:
        if self.ports.bundles is None:
            raise RuntimeError("no bundle codec configured for this ASEC application boundary")
        return self.ports.bundles.import_bundle(content, mode=mode)

    def open_workspace(self, project_id: str, *, task_id: str | None = None, writable: bool = False) -> WorkspaceHandle:
        return self.ports.workspaces.open(project_id, task_id=task_id, writable=writable)

    def try_acquire_lock(self, name: str, *, owner: str, ttl_seconds: int | None = None) -> LockHandle | None:
        return self.ports.locks.try_acquire(name, owner=owner, ttl_seconds=ttl_seconds)

    def release_lock(self, handle: LockHandle) -> None:
        self.ports.locks.release(handle)
