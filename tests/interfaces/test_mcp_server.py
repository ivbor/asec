from __future__ import annotations

from contextlib import contextmanager
from dataclasses import dataclass, field
from datetime import datetime, timezone
from pathlib import Path
from io import StringIO
import asyncio
import json

from asec.application import AsecApplication, AsecPorts
from asec.application import runtime_ports_from_context
from asec.runtime.app import AppContext
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.interfaces.mcp import AsecMcpServer, create_mcp_server, serve_stdio_async
from asec.ports import LockHandle, ToolExecutionResult, WorkspaceHandle


def call_tool(server: AsecMcpServer, *args, **kwargs):
    return asyncio.run(server.call_tool(*args, **kwargs))


def handle_json_rpc(server: AsecMcpServer, *args, **kwargs):
    return asyncio.run(server.handle_json_rpc(*args, **kwargs))


def serve_stdio(server: AsecMcpServer, *args, **kwargs):
    return asyncio.run(serve_stdio_async(server, *args, **kwargs))


def test_runtime_mcp_exposes_serial_case_projection(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Case", "Desc", str(config.root)))
    task_id = create_task(
        conn, config,
        TaskCreate(project_id=project_id, title="Case", goal="Inspect", owner_role="engineer", owned_paths=["src"], acceptance_criteria=["inspected"]),
    )
    server = create_mcp_server(AsecApplication(runtime_ports_from_context(AppContext(config), conn)))

    result = tool_payload(call_tool(server, "asec.cases.get_projection", {"task_id": task_id}))
    validation = tool_payload(call_tool(server, "asec.cases.validate_choice", {"task_id": task_id, "choice_id": "inspect"}))
    inspected = tool_payload(call_tool(server, "asec.cases.step", {"task_id": task_id, "choice": "inspect"}))
    stopped = tool_payload(call_tool(server, "asec.cases.stop", {"task_id": task_id, "reason": "operator review complete"}))

    assert result["case"]["case_id"] == task_id
    assert validation["validation"]["accepted"] is True
    assert validation["validation"]["allowed_choices"] == ["inspect"]
    assert inspected["choice"] == "inspect"
    assert inspected["case"]["available_choices"] == ["implement"]
    assert stopped["case"]["available_choices"] == ["stop"]
    assert stopped["stop_artifact_id"]
    tool_names = {tool["name"] for tool in server.list_tools()["tools"]}
    assert {"asec.cases.get_projection", "asec.cases.step", "asec.cases.stop"} <= tool_names
    assert not {name for name in tool_names if name.startswith("asec.objectives.")}


@dataclass
class FakeTransaction:
    committed: bool = False
    rolled_back: bool = False

    def commit(self):
        self.committed = True

    def rollback(self):
        self.rolled_back = True


@dataclass
class FakeState:
    rows: dict[tuple[str, str], dict[str, object]] = field(default_factory=dict)

    @contextmanager
    def transaction(self):
        yield FakeTransaction()

    def fetch_one(self, collection, key):
        return self.rows.get((collection, key))

    def fetch_many(self, collection, *, filters=None):
        filters = filters or {}
        rows = [value for (row_collection, _), value in self.rows.items() if row_collection == collection]
        return [row for row in rows if all(row.get(name) == value for name, value in filters.items())]

    def put(self, collection, key, value):
        self.rows[(collection, key)] = dict(value)


@dataclass
class FakeArtifacts:
    rows: dict[str, bytes] = field(default_factory=dict)

    def read(self, artifact_id):
        return self.rows[artifact_id]

    def write(self, *, kind, content, metadata=None):
        artifact_id = f"{kind}-1"
        self.rows[artifact_id] = content
        return artifact_id


class FakeModels:
    async def complete(self, *, role, prompt, system_prompt=None, metadata=None):
        return {"content": prompt}


@dataclass
class FakeTools:
    requests: list[object] = field(default_factory=list)

    async def execute(self, request):
        self.requests.append(request)
        return ToolExecutionResult(exit_code=0, stdout=str(request.arguments["request_id"]))


@dataclass
class FakeApprovals:
    approvals: list[object] = field(default_factory=list)

    def record(self, approval):
        self.approvals.append(approval)
        return {"approval_id": "approval-1", "artifact_id": "approval-artifact-1"}


@dataclass
class FakeTasks:
    specs: list[object] = field(default_factory=list)

    def create_implementation_task(self, spec, *, actor="operator"):
        self.specs.append((spec, actor))
        return "task-1"


class FakeWorkspaces:
    def open(self, project_id, *, task_id=None, writable=False):
        return WorkspaceHandle(root=Path("/repo"), metadata={"project_id": project_id, "task_id": task_id, "writable": writable})


class FakeContext:
    def assemble(self, *, project_id, task_id, paths=()):
        return {"project_id": project_id, "task_id": task_id}

    def query(self, *, bundle_id, kind, query=None, limit=50):
        return {"bundle_id": bundle_id, "kind": kind}


@dataclass
class FakeLocks:
    released: list[LockHandle] = field(default_factory=list)
    held_names: set[str] = field(default_factory=set)

    def try_acquire(self, name, *, owner, ttl_seconds=None):
        if name == "held" or name in self.held_names:
            return None
        return LockHandle(name=name, token=owner, metadata={"ttl_seconds": ttl_seconds})

    def release(self, handle):
        self.released.append(handle)


@dataclass
class FakeEvents:
    events: list[dict[str, object]] = field(default_factory=list)

    def emit(self, *, event_type, target_type, target_id, metadata=None):
        self.events.append({"event_type": event_type, "target_type": target_type, "target_id": target_id, "metadata": dict(metadata or {})})


class FakeClock:
    def now(self):
        return datetime(2026, 9, 13, tzinfo=timezone.utc)


class FakeIds:
    def new_id(self, prefix=None):
        return f"{prefix or id}-1"


class FakeBundles:
    def export_bundle(self, *, project_id, collections=()):
        return json.dumps({"project_id": project_id, "collections": list(collections)}).encode("utf-8")

    def import_bundle(self, content, *, mode="validate"):
        payload = json.loads(content.decode("utf-8"))
        return {"ok": True, "mode": mode, "project_id": payload["project_id"]}


def make_server(*, held_locks=None):
    state = FakeState()
    artifacts = FakeArtifacts()
    tools = FakeTools()
    approvals = FakeApprovals()
    tasks = FakeTasks()
    locks = FakeLocks(held_names=set(held_locks or []))
    events = FakeEvents()
    app = AsecApplication(
        AsecPorts(
            state=state,
            artifacts=artifacts,
            models=FakeModels(),
            tools=tools,
            workspaces=FakeWorkspaces(),
            context=FakeContext(),
            locks=locks,
            events=events,
            clock=FakeClock(),
            ids=FakeIds(),
            approvals=approvals,
            tasks=tasks,
            bundles=FakeBundles(),
        )
    )
    return create_mcp_server(app), state, artifacts, tools, locks, events


def tool_payload(result):
    return json.loads(result["content"][0]["text"])


def test_mcp_server_lists_initial_asec_tools():
    server, _, _, _, _, _ = make_server()

    assert isinstance(server, AsecMcpServer)
    names = {tool["name"] for tool in server.list_tools()["tools"]}

    assert "asec.state.fetch_one" in names
    assert "asec.state.fetch_many" in names
    assert "asec.state.put" not in names
    assert "asec.artifact.read" in names
    assert "asec.artifact.write" not in names
    assert "asec.bundle.export" in names
    assert "asec.bundle.validate_import" in names
    assert "asec.tool.execute_existing_request" in names
    assert "asec.projects.get" in names
    assert "asec.projects.list" in names
    assert "asec.tasks.get" in names
    assert "asec.tasks.list" in names
    assert "asec.tasks.create_implementation" in names
    assert "asec.a2a.message.send" in names
    assert "asec.a2a.tasks.get" in names
    assert "asec.a2a.tasks.list" in names
    assert "asec.a2a.tasks.events" in names
    assert "asec.a2a.tasks.stream" in names
    assert "asec.a2a.tasks.claim" in names
    assert "asec.a2a.tasks.complete" in names
    assert "asec.a2a.tasks.cancel" in names
    assert "asec.a2a.push_notifications.list" in names
    assert "asec.tool_gap.list" in names
    assert "asec.tool_gap.show" in names
    assert "asec.tool_gap.approve_implementation" in names
    assert "asec.tool_gap.reject" in names
    assert "asec.tool_gap.mark_implemented" in names
    assert "asec.tool_gap.enable" in names
    assert "asec.tool_gap.disable" in names
    assert "asec.tool_gap.registry.list" in names
    assert "asec.tool_gap.registry.show" in names
    assert "asec.tool_gap.registry.update" in names



def test_mcp_generic_mutation_tools_require_explicit_opt_in():
    server, state, artifacts, *_ = make_server()
    opt_in = create_mcp_server(server.app, allow_generic_mutation_tools=True)

    names = {tool["name"] for tool in opt_in.list_tools()["tools"]}
    put = tool_payload(
        call_tool(opt_in, 
            "asec.state.put",
            {"collection": "capabilities", "key": "capability-1", "value": {"status": "available"}},
        )
    )
    artifact = tool_payload(
        call_tool(opt_in, 
            "asec.artifact.write",
            {"kind": "mcp-test", "content": "hello", "metadata": {"source": "test"}},
        )
    )

    assert "asec.state.put" in names
    assert "asec.artifact.write" in names
    assert put == {"ok": True}
    assert state.fetch_one("capabilities", "capability-1") == {"status": "available"}
    assert artifact == {"artifact_id": "mcp-test-1"}
    assert artifacts.rows["mcp-test-1"] == b"hello"


def test_mcp_state_and_artifact_handlers_use_application_boundary():
    server, state, artifacts, _, _, _ = make_server()
    state.put("capabilities", "capability-1", {"status": "available"})
    artifacts.rows["artifact-1"] = b"hello"

    one = tool_payload(call_tool(server, "asec.state.fetch_one", {"collection": "capabilities", "key": "capability-1"}))
    many = tool_payload(call_tool(server, "asec.state.fetch_many", {"collection": "capabilities", "filters": {"status": "available"}}))
    artifact = tool_payload(call_tool(server, "asec.artifact.read", {"artifact_id": "artifact-1"}))

    assert one == {"record": {"status": "available"}}
    assert many == {"records": [{"status": "available"}]}
    assert artifact == {"content": "hello"}


def test_mcp_generic_state_tools_deny_unlisted_collections_by_default():
    server, state, _, _, _, _ = make_server()
    state.put("secrets", "secret-1", {"value": "hidden"})

    denied = call_tool(server, "asec.state.fetch_one", {"collection": "secrets", "key": "secret-1"})
    denied_a2a = call_tool(server, "asec.state.fetch_one", {"collection": "a2a_tasks", "key": "task-1"})
    denied_tasks = call_tool(server, "asec.state.fetch_one", {"collection": "tasks", "key": "task-1"})
    allowed_server = create_mcp_server(server.app, generic_state_collections=("secrets",))
    allowed = tool_payload(call_tool(allowed_server, "asec.state.fetch_one", {"collection": "secrets", "key": "secret-1"}))

    assert denied["isError"] is True
    assert tool_payload(denied)["error"] == {
        "class": "JsonRpcInvalidParams",
        "message": "generic MCP state access is not allowed for collection: secrets",
    }
    assert denied_a2a["isError"] is True
    assert tool_payload(denied_a2a)["error"] == {
        "class": "JsonRpcInvalidParams",
        "message": "generic MCP state access is not allowed for collection: a2a_tasks",
    }
    assert denied_tasks["isError"] is True
    assert tool_payload(denied_tasks)["error"] == {
        "class": "JsonRpcInvalidParams",
        "message": "generic MCP state access is not allowed for collection: tasks",
    }
    assert allowed == {"record": {"value": "hidden"}}


def test_mcp_project_and_task_tools_replace_generic_state_reads():
    server, state, _, _, _, _ = make_server()
    state.put("projects", "project-1", {"id": "project-1", "name": "Project"})
    state.put("tasks", "task-1", {"id": "task-1", "project_id": "project-1", "status": "ready"})
    state.put("tasks", "task-2", {"id": "task-2", "project_id": "project-1", "status": "blocked"})

    project = tool_payload(call_tool(server, "asec.projects.get", {"project_id": "project-1"}))
    projects = tool_payload(call_tool(server, "asec.projects.list", {}))
    task = tool_payload(call_tool(server, "asec.tasks.get", {"task_id": "task-1"}))
    tasks = tool_payload(call_tool(server, "asec.tasks.list", {"project_id": "project-1", "status": "ready"}))
    created = tool_payload(call_tool(server, 
        "asec.tasks.create_implementation",
        {
            "project_id": "project-1",
            "title": "Implement thing",
            "goal": "Ship it",
            "owned_paths": ["asec"],
            "acceptance_criteria": ["works"],
            "actor": "operator",
        },
    ))

    assert project == {"project": {"id": "project-1", "name": "Project"}}
    assert projects == {"projects": [{"id": "project-1", "name": "Project"}]}
    assert task == {"task": {"id": "task-1", "project_id": "project-1", "status": "ready"}}
    assert tasks == {"tasks": [{"id": "task-1", "project_id": "project-1", "status": "ready"}]}
    assert created == {"task_id": "task-1"}


def test_mcp_a2a_tools_cover_task_lifecycle_without_generic_state_access():
    server, state, _, _, _, events = make_server()

    submitted = tool_payload(call_tool(server, 
        "asec.a2a.message.send",
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Build this asynchronously."}],
                "kind": "message",
            },
            "pushNotification": {"url": "https://client.example/a2a"},
        },
    ))
    task_id = submitted["id"]
    push_id = tool_payload(call_tool(server, "asec.a2a.push_notifications.list", {"taskId": task_id}))["pushNotifications"][0]["id"]
    fetched = tool_payload(call_tool(server, "asec.a2a.tasks.get", {"task_id": task_id}))
    listed = tool_payload(call_tool(server, "asec.a2a.tasks.list", {"status": "submitted"}))
    event_snapshot = tool_payload(call_tool(server, "asec.a2a.tasks.events", {"task_id": task_id}))
    stream = tool_payload(call_tool(server, "asec.a2a.tasks.stream", {"task_id": task_id}))
    claimed = tool_payload(call_tool(server, "asec.a2a.tasks.claim", {"task_id": task_id, "owner": "mcp-worker", "lease_seconds": 60}))
    missing_lease = call_tool(server, "asec.a2a.tasks.complete", {"task_id": task_id})
    completed = tool_payload(call_tool(server, 
        "asec.a2a.tasks.complete",
        {"task_id": task_id, "lease_token": claimed["lease"]["token"], "message": "Done."},
    ))

    assert fetched["id"] == task_id
    assert listed["tasks"][0]["id"] == task_id
    assert event_snapshot["events"][0]["taskId"] == task_id
    assert "event: status-update" in stream["stream"]
    assert push_id == "a2a-push-1"
    assert claimed["lease"]["owner"] == "mcp-worker"
    assert missing_lease["isError"] is True
    assert completed["status"]["state"] == "completed"
    assert state.fetch_one("a2a_tasks", task_id)["status"] == "completed"
    assert [event["event_type"] for event in events.events] == [
        "a2a.message.submitted",
        "a2a.task.lease_acquired",
        "a2a.task.completed",
    ]


def test_mcp_generic_state_mutation_tools_respect_collection_policy():
    server, state, _, _, _, _ = make_server()
    opt_in = create_mcp_server(server.app, allow_generic_mutation_tools=True)

    denied = call_tool(opt_in, "asec.state.put", {"collection": "secrets", "key": "secret-1", "value": {"value": "hidden"}})
    allowed_server = create_mcp_server(
        server.app,
        allow_generic_mutation_tools=True,
        generic_state_collections=("secrets",),
    )

    assert denied["isError"] is True
    assert state.fetch_one("secrets", "secret-1") is None
    allowed = tool_payload(
        call_tool(allowed_server, "asec.state.put", {"collection": "secrets", "key": "secret-1", "value": {"value": "hidden"}})
    )
    assert allowed == {"ok": True}
    assert state.fetch_one("secrets", "secret-1") == {"value": "hidden"}


def test_mcp_bundle_handlers_use_application_boundary():
    server, _, _, _, _, _ = make_server()

    exported = tool_payload(call_tool(server, "asec.bundle.export", {"project_id": "project-1", "collections": ["tasks"]}))
    validated = tool_payload(call_tool(server, "asec.bundle.validate_import", {"content": exported["content"]}))

    assert json.loads(exported["content"]) == {"project_id": "project-1", "collections": ["tasks"]}
    assert validated == {"ok": True, "mode": "validate", "project_id": "project-1"}


def test_mcp_lock_workspace_and_tool_handlers_use_ports():
    server, _, _, tools, locks, _ = make_server()

    workspace = tool_payload(call_tool(server, "asec.workspace.open", {"project_id": "project-1", "task_id": "task-1", "writable": True}))
    acquired = tool_payload(call_tool(server, "asec.lock.try_acquire", {"name": "dispatch", "owner": "operator", "ttl_seconds": 30}))
    blocked = tool_payload(call_tool(server, "asec.lock.try_acquire", {"name": "held", "owner": "operator"}))
    released = tool_payload(call_tool(server, "asec.lock.release", {"name": "dispatch", "token": "operator"}))
    executed = tool_payload(call_tool(server, "asec.tool.execute_existing_request", {"request_id": "request-1", "timeout_seconds": 10}))

    assert workspace["root"] == "/repo"
    assert acquired["acquired"] is True
    assert blocked == {"acquired": False, "handle": None}
    assert released == {"ok": True}
    assert locks.released == [LockHandle(name="dispatch", token="operator")]
    assert executed["stdout"] == "request-1"
    assert tools.requests[0].arguments["timeout_seconds"] == 10


def test_mcp_json_rpc_dispatch_and_error_shape():
    server, state, _, _, _, _ = make_server()
    state.put("tasks", "task-1", {"status": "ready"})

    initialized = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 1, "method": "initialize"})
    listed = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 2, "method": "tools/list"})
    called = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 3, "method": "tools/call", "params": {"name": "asec.tasks.get", "arguments": {"task_id": "task-1"}}})
    unknown = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 4, "method": "missing"})
    invalid_params = handle_json_rpc(server, {"jsonrpc": "2.0", "id": 5, "method": "resources/read", "params": {}})

    assert initialized["result"]["serverInfo"]["name"] == "asec"
    assert listed["result"]["tools"]
    assert tool_payload(called["result"]) == {"task": {"status": "ready"}}
    assert unknown["error"]["code"] == -32601
    assert invalid_params["error"] == {"code": -32602, "message": "uri is required"}


def test_mcp_resources_can_be_listed_and_read():
    server, _, _, _, _, _ = make_server()

    listed = server.list_resources()
    worker_resource = server.read_resource("asec://instructions/worker/v1")
    schema_resource = handle_json_rpc(server, {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "resources/read",
        "params": {"uri": "asec://schemas/tool-result/v1"},
    })

    uris = {resource["uri"] for resource in listed["resources"]}
    assert "asec://instructions/worker/v1" in uris
    assert "asec://instructions/external-agent/v1" in uris
    assert "asec://schemas/tool-result/v1" in uris
    assert worker_resource["contents"][0]["mimeType"] == "text/markdown"
    assert "path expansion" in worker_resource["contents"][0]["text"]
    assert schema_resource["result"]["contents"][0]["mimeType"] == "application/json"
    assert json.loads(schema_resource["result"]["contents"][0]["text"])["title"] == "ASEC Tool Result"

    external_agent = server.read_resource("asec://instructions/external-agent/v1")
    assert "source of truth" in external_agent["contents"][0]["text"]
    assert "tool-gap proposal" in external_agent["contents"][0]["text"]


def test_mcp_unknown_resource_read_returns_json_rpc_error():
    server, _, _, _, _, _ = make_server()

    result = handle_json_rpc(server, {
        "jsonrpc": "2.0",
        "id": 1,
        "method": "resources/read",
        "params": {"uri": "asec://missing"},
    })

    assert result["error"]["code"] == -32004
    assert "unknown MCP resource" in result["error"]["message"]


def test_mcp_json_rpc_masks_unexpected_errors(monkeypatch):
    server, *_ = make_server()

    def fail():
        raise RuntimeError("database password leaked")

    monkeypatch.setattr(server, "list_resources", fail)

    result = handle_json_rpc(server, 
        {
            "jsonrpc": "2.0",
            "id": 1,
            "method": "resources/list",
        }
    )

    assert result["error"] == {"code": -32000, "message": "internal MCP server error"}


def test_mcp_tool_errors_are_returned_as_tool_results():
    server, _, _, _, _, _ = make_server()

    result = call_tool(server, "asec.tasks.get", {})

    assert result["isError"] is True
    assert tool_payload(result)["error"]["message"] == "task_id is required"

def test_stdio_runner_handles_json_rpc_lines():
    server, state, _, _, _, _ = make_server()
    state.put("tasks", "task-1", {"status": "ready"})
    stdin = StringIO(
        json.dumps({"jsonrpc": "2.0", "id": 1, "method": "tools/list"})
        + "\n"
        + json.dumps({
            "jsonrpc": "2.0",
            "id": 2,
            "method": "tools/call",
            "params": {"name": "asec.tasks.get", "arguments": {"task_id": "task-1"}},
        })
        + "\n"
    )
    stdout = StringIO()

    serve_stdio(server, stdin=stdin, stdout=stdout)

    lines = [json.loads(line) for line in stdout.getvalue().splitlines()]
    assert lines[0]["result"]["tools"]
    assert tool_payload(lines[1]["result"]) == {"task": {"status": "ready"}}
