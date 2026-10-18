from __future__ import annotations

import asyncio
import sqlite3
import json

from asec.application import (
    ModelClientPortAdapter,
    RuntimeApprovalManager,
    RuntimeArtifactStore,
    RuntimeBundleCodec,
    RuntimeContextIndexer,
    RuntimeEventSink,
    RuntimeLockManager,
    RuntimeStateStore,
    RuntimeTaskManager,
    RuntimeToolRequestExecutor,
    RuntimeWorkspaceProvider,
    SystemClock,
    UnconfiguredModelPort,
    UnsupportedBundleCodec,
    UuidGenerator,
    runtime_ports_from_context,
)
from asec.model_clients.base import ModelResponse
from asec.monitoring.artifacts import write_artifact
from asec.ports import ApprovalDecision, ApprovalManager, ArtifactStore, BundleCodec, ContextIndexer, EventSink, LockManager, ModelPort, StateStore, TaskImplementationSpec, TaskManager, ToolExecutionRequest, ToolExecutor, WorkspaceProvider
from asec.runtime.app import AppContext
from asec.runtime.config import Config


def memory_conn():
    conn = sqlite3.connect(":memory:")
    conn.row_factory = sqlite3.Row
    return conn


def test_runtime_state_store_satisfies_port_protocol_and_handles_id_rows():
    conn = memory_conn()
    conn.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, status TEXT, title TEXT)")
    store = RuntimeStateStore(conn)

    assert isinstance(store, StateStore)

    store.put("tasks", "task-1", {"status": "ready", "title": "Portable boundary"})
    store.put("tasks", "task-2", {"status": "blocked", "title": "Other"})

    assert store.fetch_one("tasks", "task-1") == {"id": "task-1", "status": "ready", "title": "Portable boundary"}
    assert store.fetch_many("tasks", filters={"status": "ready"}) == [
        {"id": "task-1", "status": "ready", "title": "Portable boundary"}
    ]


def test_runtime_state_store_rejects_unsafe_collection_names():
    store = RuntimeStateStore(memory_conn())

    try:
        store.fetch_one("tasks; DROP TABLE tasks", "task-1")
    except ValueError as exc:
        assert "unsafe SQL identifier" in str(exc)
    else:
        raise AssertionError("unsafe collection name was accepted")


def test_clock_id_workspace_and_tool_adapters_are_importable_ports(tmp_path):
    config = Config.from_root(tmp_path, database_backend="sqlite")
    workspace = RuntimeWorkspaceProvider(config)
    tool_executor = RuntimeToolRequestExecutor(memory_conn(), config)

    assert SystemClock().now().tzinfo is not None
    assert UuidGenerator().new_id("task").startswith("task-")
    assert isinstance(workspace, WorkspaceProvider)
    assert workspace.open("project-1", task_id="task-1", writable=True).root == tmp_path.resolve()
    assert isinstance(tool_executor, ToolExecutor)

    try:
        asyncio.run(tool_executor.execute(ToolExecutionRequest(tool_name="run_existing_request")))
    except ValueError as exc:
        assert "request_id" in str(exc)
    else:
        raise AssertionError("tool request executor accepted a missing request_id")


def test_model_client_adapter_satisfies_model_port():
    class Client:
        async def complete(self, request):
            assert request.metadata["role"] == "worker"
            return ModelResponse(content=request.prompt.upper(), exit_code=0, model="fake", token_usage={"total": 1})

    adapter = ModelClientPortAdapter(Client(), working_directory="/tmp")

    assert isinstance(adapter, ModelPort)
    assert asyncio.run(adapter.complete(role="worker", prompt="ok")) == {
        "content": "OK",
        "exit_code": 0,
        "stderr": "",
        "model": "fake",
        "token_usage": {"total": 1},
        "duration_ms": None,
    }


def test_runtime_lock_manager_uses_existing_nonblocking_lock_api(conn):
    manager = RuntimeLockManager(conn)

    assert isinstance(manager, LockManager)
    first = manager.try_acquire("dispatch:project-1", owner="operator", ttl_seconds=60)
    second = manager.try_acquire("dispatch:project-1", owner="other", ttl_seconds=60)

    assert first is not None
    assert second is None

    manager.release(first)
    assert manager.try_acquire("dispatch:project-1", owner="other", ttl_seconds=60) is not None


def test_runtime_artifact_and_event_adapters_persist_through_existing_runtime(conn, config):
    artifacts = RuntimeArtifactStore(conn, config, created_by="adapter-test")
    events = RuntimeEventSink(conn, config, actor="adapter-test")

    assert isinstance(artifacts, ArtifactStore)
    assert isinstance(events, EventSink)

    artifact_id = artifacts.write(kind="summary", content=b"portable payload")
    events.emit(event_type="adapter.checked", target_type="artifact", target_id=artifact_id, metadata={"ok": True})

    assert artifacts.read(artifact_id) == b"portable payload"
    row = conn.execute("SELECT event_type, target_type, target_id FROM audit_events WHERE target_id = ?", (artifact_id,)).fetchone()
    assert dict(row) == {"event_type": "adapter.checked", "target_type": "artifact", "target_id": artifact_id}


def test_runtime_context_indexer_queries_existing_context_bundle_artifact(conn, config):
    bundle_id = write_artifact(
        conn,
        config,
        "context_bundle",
        {"ranked_paths": [{"path": "asec/application/adapters.py"}, {"path": "asec/worker/worker.py"}]},
        created_by="adapter-test",
    )
    indexer = RuntimeContextIndexer(conn, config)

    assert isinstance(indexer, ContextIndexer)
    assert indexer.query(bundle_id=bundle_id, kind="ranked_paths", query="adapter", limit=5) == {
        "bundle_id": bundle_id,
        "kind": "ranked_paths",
        "result": [{"path": "asec/application/adapters.py"}],
    }


def test_bundle_and_unconfigured_model_adapters_fail_with_clear_boundaries():
    try:
        UnsupportedBundleCodec().export_bundle(project_id="project-1")
    except RuntimeError as exc:
        assert "no bundle codec configured" in str(exc)
    else:
        raise AssertionError("unsupported bundle codec exported data")

    try:
        asyncio.run(UnconfiguredModelPort().complete(role="worker", prompt="hello"))
    except RuntimeError as exc:
        assert "no model client configured" in str(exc)
    else:
        raise AssertionError("unconfigured model port completed a request")


def test_runtime_bundle_codec_exports_project_scoped_state_and_validates_import():
    conn = memory_conn()
    conn.execute("CREATE TABLE projects (id TEXT PRIMARY KEY, name TEXT)")
    conn.execute("CREATE TABLE tasks (id TEXT PRIMARY KEY, project_id TEXT, title TEXT, api_token TEXT)")
    conn.execute("CREATE TABLE global_settings (id TEXT PRIMARY KEY, value TEXT)")
    conn.execute(
        """
        CREATE TABLE audit_events (
            id TEXT PRIMARY KEY,
            actor TEXT NOT NULL,
            event_type TEXT NOT NULL,
            target_type TEXT NOT NULL,
            target_id TEXT NOT NULL,
            metadata TEXT NOT NULL DEFAULT '{}',
            artifact_id TEXT,
            created_at TEXT NOT NULL
        )
        """
    )
    conn.execute("INSERT INTO projects (id, name) VALUES (?, ?)", ("project-1", "Portable"))
    conn.execute("INSERT INTO projects (id, name) VALUES (?, ?)", ("project-2", "Other"))
    conn.execute("INSERT INTO tasks (id, project_id, title, api_token) VALUES (?, ?, ?, ?)", ("task-1", "project-1", "Export me", "secret-token"))
    conn.execute("INSERT INTO tasks (id, project_id, title, api_token) VALUES (?, ?, ?, ?)", ("task-2", "project-2", "Leave me", "other-token"))
    codec = RuntimeBundleCodec(conn, default_collections=("projects", "tasks"))

    assert isinstance(codec, BundleCodec)
    exported = codec.export_bundle(project_id="project-1")
    payload = json.loads(exported.decode("utf-8"))
    validated = codec.import_bundle(exported, mode="validate")

    assert payload["schema_version"] == 1
    assert payload["artifact_content"]["included"] is False
    assert payload["redaction"]["strategy"] == "column-name marker redaction"
    assert payload["collections"]["projects"] == [{"id": "project-1", "name": "Portable"}]
    assert payload["collections"]["tasks"] == [{"id": "task-1", "project_id": "project-1", "title": "Export me", "api_token": "[REDACTED]"}]
    assert validated == {
        "ok": True,
        "mode": "validate",
        "project_id": "project-1",
        "collection_counts": {"projects": 1, "tasks": 1},
        "conflicts": [{"collection": "tasks", "id": "task-1"}],
        "restored_rows": 0,
    }

    try:
        codec.export_bundle(project_id="project-1", collections=("global_settings",))
    except ValueError as exc:
        assert "not project-scoped" in str(exc)
    else:
        raise AssertionError("bundle codec exported an unscoped collection")

    conn.execute("UPDATE tasks SET title = ? WHERE id = ?", ("Changed", "task-1"))
    try:
        codec.import_bundle(exported, mode="restore")
    except ValueError as exc:
        assert "restore has conflicts" in str(exc)
    else:
        raise AssertionError("bundle restore overwrote a changed row without explicit overwrite")

    restored = codec.import_bundle(exported, mode="restore_overwrite")
    restored_again = codec.import_bundle(exported, mode="restore")
    row = conn.execute("SELECT title FROM tasks WHERE id = ?", ("task-1",)).fetchone()
    event = conn.execute("SELECT event_type, target_type, target_id, metadata FROM audit_events WHERE event_type = ?", ("bundle.imported",)).fetchone()

    assert restored == {
        "ok": True,
        "mode": "restore_overwrite",
        "project_id": "project-1",
        "collection_counts": {"projects": 1, "tasks": 1},
        "conflicts": [{"collection": "tasks", "id": "task-1"}],
        "restored_rows": 2,
    }
    assert restored_again["ok"] is True
    assert restored_again["restored_rows"] == 0
    assert row["title"] == "Export me"
    assert event is not None
    assert dict(event)["event_type"] == "bundle.imported"
    assert dict(event)["target_type"] == "project"
    assert dict(event)["target_id"] == "project-1"
    assert json.loads(event["metadata"])["artifact_content_included"] is False

    bad_payload = {
        **payload,
        "collections": {"tasks": [{"id": "task-3", "project_id": "project-2", "title": "Wrong project"}]},
    }
    try:
        codec.import_bundle(json.dumps(bad_payload).encode("utf-8"), mode="restore")
    except ValueError as exc:
        assert "mismatched project_id" in str(exc)
    else:
        raise AssertionError("bundle codec restored a mismatched project row")


def test_runtime_ports_factory_wires_existing_app_context(conn, tmp_path):
    app = AppContext(Config.from_root(tmp_path, database_backend="sqlite"))
    ports = runtime_ports_from_context(app, conn, actor="adapter-test")

    assert isinstance(ports.state, StateStore)
    assert isinstance(ports.artifacts, ArtifactStore)
    assert isinstance(ports.context, ContextIndexer)
    assert isinstance(ports.events, EventSink)
    assert isinstance(ports.locks, LockManager)
    assert isinstance(ports.approvals, ApprovalManager)
    assert isinstance(ports.tasks, TaskManager)
    assert isinstance(ports.bundles, BundleCodec)
    assert isinstance(ports.tools, ToolExecutor)
    assert isinstance(ports.workspaces, WorkspaceProvider)
    assert ports.workspaces.open("project-1").root == tmp_path.resolve()


def test_runtime_task_manager_creates_tasks_through_control_layer(conn, config):
    from asec.control.models import ProjectCreate
    from asec.control.projects import create_project

    project_id = create_project(conn, config, ProjectCreate("Portable Tasks", "Desc", "."))
    manager = RuntimeTaskManager(conn, config)

    task_id = manager.create_implementation_task(
        TaskImplementationSpec(
            project_id=project_id,
            title="Implement tool",
            goal="Add approved tool.",
            owned_paths=["asec/tools"],
            acceptance_criteria=["tool is available"],
            source_artifact_id="artifact-1",
            metadata={"tool_name": "asec.custom.tool"},
        ),
        actor="operator",
    )

    row = conn.execute("SELECT title, goal, status FROM tasks WHERE id = ?", (task_id,)).fetchone()
    assert dict(row) == {"title": "Implement tool", "goal": "Add approved tool.", "status": "planned"}


def test_runtime_approval_manager_records_control_approval(conn, config):
    manager = RuntimeApprovalManager(conn, config)

    result = manager.record(
        ApprovalDecision(
            target_type="tool_gap",
            target_id="proposal-1",
            decision="approved",
            actor="operator",
            project_id="project-1",
            reason="Approved missing tool implementation.",
            metadata={"tool_name": "asec.custom.tool"},
        )
    )

    assert result["approval_id"]
    assert result["artifact_id"]
    row = conn.execute("SELECT target_type, target_id, decision, actor FROM approvals WHERE id = ?", (result["approval_id"],)).fetchone()
    assert dict(row) == {"target_type": "tool_gap", "target_id": "proposal-1", "decision": "approved", "actor": "operator"}
