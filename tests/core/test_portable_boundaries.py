from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
import asyncio

from asec.application import AsecApplication, AsecPorts
from asec.ports import LockHandle, ToolExecutionRequest, ToolExecutionResult, WorkspaceHandle


@dataclass
class FakeTransaction:
    committed: bool = False
    rolled_back: bool = False

    def commit(self) -> None:
        self.committed = True

    def rollback(self) -> None:
        self.rolled_back = True


@dataclass
class FakeStateStore:
    values: dict[tuple[str, str], dict[str, object]] = field(default_factory=dict)
    transaction_obj: FakeTransaction = field(default_factory=FakeTransaction)

    @contextmanager
    def transaction(self):
        yield self.transaction_obj

    def fetch_one(self, collection, key):
        return self.values.get((collection, key))

    def fetch_many(self, collection, *, filters=None):
        return [value for (stored_collection, _), value in self.values.items() if stored_collection == collection]

    def put(self, collection, key, value):
        self.values[(collection, key)] = dict(value)


@dataclass
class FakeArtifacts:
    values: dict[str, bytes] = field(default_factory=dict)

    def read(self, artifact_id):
        return self.values[artifact_id]

    def write(self, *, kind, content, metadata=None):
        artifact_id = f"{kind}-1"
        self.values[artifact_id] = content
        return artifact_id


class FakeModels:
    async def complete(self, *, role, prompt, system_prompt=None, metadata=None):
        return {"role": role, "content": prompt}


class FakeTools:
    async def execute(self, request):
        return ToolExecutionResult(exit_code=0, stdout=request.tool_name)


class FakeWorkspaces:
    def open(self, project_id, *, task_id=None, writable=False):
        return WorkspaceHandle(root=Path("/tmp/workspace"), metadata={"writable": writable})


class FakeContext:
    def assemble(self, *, project_id, task_id, paths=()):
        return {"project_id": project_id, "task_id": task_id, "paths": list(paths)}

    def query(self, *, bundle_id, kind, query=None, limit=50):
        return {"bundle_id": bundle_id, "kind": kind, "limit": limit}


@dataclass
class FakeLocks:
    released: list[LockHandle] = field(default_factory=list)

    def try_acquire(self, name, *, owner, ttl_seconds=None):
        return LockHandle(name=name, token=f"{owner}:{name}")

    def release(self, handle):
        self.released.append(handle)


@dataclass
class FakeEvents:
    events: list[dict[str, object]] = field(default_factory=list)

    def emit(self, *, event_type, target_type, target_id, metadata=None):
        self.events.append({
            "event_type": event_type,
            "target_type": target_type,
            "target_id": target_id,
            "metadata": dict(metadata or {}),
        })


class FakeClock:
    def now(self):
        return datetime(2026, 9, 12, tzinfo=timezone.utc)


class FakeIds:
    def new_id(self, prefix=None):
        return f"{prefix or id}-1"


class FakeBundles:
    def export_bundle(self, *, project_id, collections=()):
        return f"{project_id}:{','.join(collections)}".encode("utf-8")

    def import_bundle(self, content, *, mode="validate"):
        return {"mode": mode, "content": content.decode("utf-8")}


def make_app():
    events = FakeEvents()
    locks = FakeLocks()
    state = FakeStateStore()
    app = AsecApplication(
        AsecPorts(
            state=state,
            artifacts=FakeArtifacts(),
            models=FakeModels(),
            tools=FakeTools(),
            workspaces=FakeWorkspaces(),
            context=FakeContext(),
            locks=locks,
            events=events,
            clock=FakeClock(),
            ids=FakeIds(),
            bundles=FakeBundles(),
        )
    )
    return app, state, events, locks


def test_portable_boundary_imports_without_runtime_backend():
    app, _, _, _ = make_app()

    assert app.new_id("task") == "task-1"
    assert app.now() == datetime(2026, 9, 12, tzinfo=timezone.utc)


def test_application_services_use_ports_for_state_artifacts_tools_and_locks():
    app, state, events, locks = make_app()

    app.put_state("tasks", "task-1", {"status": "ready"})
    artifact_id = app.write_artifact(kind="summary", content=b"payload")
    tool_result = asyncio.run(app.execute_tool(ToolExecutionRequest(tool_name="git_status")))
    handle = app.try_acquire_lock("dispatch:project-1", owner="operator")
    app.release_lock(handle)
    app.emit_event(event_type="task.ready", target_type="task", target_id="task-1")

    assert app.fetch_state("tasks", "task-1") == {"status": "ready"}
    assert app.read_artifact(artifact_id) == b"payload"
    assert tool_result.stdout == "git_status"
    assert locks.released == [handle]
    assert events.events[0]["event_type"] == "task.ready"
    assert state.values[("tasks", "task-1")] == {"status": "ready"}


def test_application_services_delegate_portable_bundle_operations():
    app, _, _, _ = make_app()

    exported = app.export_bundle(project_id="project-1", collections=("tasks",))
    imported = app.import_bundle(exported, mode="validate")

    assert exported == b"project-1:tasks"
    assert imported == {"mode": "validate", "content": "project-1:tasks"}


def test_application_transaction_commits_or_rolls_back():
    app, state, _, _ = make_app()

    assert app.with_transaction(lambda: "done") == "done"
    assert state.transaction_obj.committed is True

    state.transaction_obj = FakeTransaction()

    try:
        app.with_transaction(lambda: (_ for _ in ()).throw(RuntimeError("boom")))
    except RuntimeError:
        pass
    else:
        raise AssertionError("transaction failure did not propagate")

    assert state.transaction_obj.rolled_back is True
