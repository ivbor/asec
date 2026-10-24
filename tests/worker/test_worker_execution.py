import asyncio
import json
from pathlib import Path

import pytest

from asec.monitoring.artifacts import read_artifact
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.model_clients.invocations import get_model_invocation_result
from asec.control.tasks import get_task
from asec.tracing import list_trace_events
from asec.worker.tool_contracts import MAX_WORKER_READ_FILE_REQUESTS
from asec.worker.worker_execution import execute_worker_task_async
from asec.worker.workers import get_worker_run
from tests.worker.test_workers import create_ready_task_with_context


class EditingClient:
    def __init__(self, root: Path, edits: dict[str, str], *, exit_code: int = 0, content: str | None = None) -> None:
        self.root = root
        self.edits = edits
        self.exit_code = exit_code
        self.content = content or "Updated implementation and noted pending tests."
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        for relative_path, content in self.edits.items():
            path = self.root / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return ModelResponse(
            content=self.content,
            exit_code=self.exit_code,
            model="fake-worker",
        )


class SlowEditingClient(EditingClient):
    def __init__(self, root: Path, edits: dict[str, str], *, delay_seconds: float) -> None:
        super().__init__(root, edits)
        self.delay_seconds = delay_seconds

    async def complete(self, request: ModelRequest) -> ModelResponse:
        await asyncio.sleep(self.delay_seconds)
        return await super().complete(request)


class FailingClient:
    async def complete(self, request: ModelRequest) -> ModelResponse:
        raise RuntimeError("codex missing")


class ToolRequestClient:
    def __init__(self, *contents: str) -> None:
        self.contents = list(contents)
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        if len(self.requests) <= len(self.contents):
            content = self.contents[len(self.requests) - 1]
        else:
            content = self.contents[-1]
        return ModelResponse(content=content, exit_code=0, model="fake-worker")


class AsyncEditingClient:
    def __init__(self, root: Path, edits: dict[str, str], *, content: str | None = None) -> None:
        self.root = root
        self.edits = edits
        self.content = content or "Updated implementation."
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        for relative_path, content in self.edits.items():
            path = self.root / relative_path
            path.parent.mkdir(parents=True, exist_ok=True)
            path.write_text(content, encoding="utf-8")
        return ModelResponse(content=self.content, exit_code=0, model="fake-async-worker")


class AsyncToolRequestClient:
    def __init__(self, *contents: str) -> None:
        self.contents = list(contents)
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        if len(self.requests) <= len(self.contents):
            content = self.contents[len(self.requests) - 1]
        else:
            content = self.contents[-1]
        return ModelResponse(content=content, exit_code=0, model="fake-async-worker")


class _AsyncClientAdapter:
    def __init__(self, client):
        self.client = client

    async def complete(self, request: ModelRequest) -> ModelResponse:
        return await self.client.complete(request)


def _async_client(client):
    return client if hasattr(client, "complete") else _AsyncClientAdapter(client)


def execute_worker_task(*args, **kwargs):
    if "client" in kwargs:
        kwargs["client"] = _async_client(kwargs["client"])
    return asyncio.run(execute_worker_task_async(*args, **kwargs))


def test_execute_worker_task_records_invocation_and_reviewable_result(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    client = EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'updated'\n"})

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=client,
        plan={"summary": "Change the module return value."},
        enforce_tool_loop=False,
    )

    assert result.changed_files == ["pkg/module.py"]
    assert result.out_of_scope_changes == []
    assert result.failures == []
    assert len(result.model_invocation_ids) == 1
    assert client.requests[0].metadata["worker_run_id"] == result.worker_run_id
    assert '"owned_paths": [' in client.requests[0].prompt
    execution_budget = json.loads(client.requests[0].prompt)["execution_budget"]
    assert execution_budget["model_timeout_seconds"] == 300.0
    assert execution_budget["model_remaining_seconds"] == 300.0

    run = get_worker_run(conn, result.worker_run_id)
    assert run["status"] == "submitted_for_review"
    assert run["result_ref"] == result.result_ref
    assert run["model_invocation_ids"] == result.model_invocation_ids
    assert get_task(conn, task_id)["status"] == "needs_review"

    invocation = get_model_invocation_result(conn, result.model_invocation_ids[0])
    assert invocation is not None
    assert invocation["role"] == "general_software_engineer"
    assert invocation["task_id"] == task_id
    assert invocation["error_class"] == "none"
    invocation_metadata = json.loads(invocation["metadata"])
    assert invocation_metadata["model_tier"] == "balanced"
    assert invocation_metadata["reasoning_effort"] == "medium"
    trace_events = list_trace_events(conn, model_invocation_id=result.model_invocation_ids[0])
    assert [event["event_type"] for event in trace_events] == [
        "model.invocation.requested",
        "model.invocation.started",
        "execution.snapshot",
        "execution.snapshot",
        "model.invocation.finished",
    ]
    assert trace_events[2]["metadata"]["model_timeout_seconds"] == 300.0
    assert trace_events[2]["metadata"]["model_remaining_seconds"] == 300.0
    assert trace_events[3]["metadata"]["model_elapsed_seconds"] >= 0
    assert {event["worker_run_id"] for event in trace_events} == {result.worker_run_id}

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["changed_files"] == ["pkg/module.py"]
    assert payload["test_status"] == "not_run"
    assert payload["failures"] == []


def test_execute_worker_task_unions_prior_lineage_changes_with_current_changes(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    client = EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'lineage'\n"})

    result = execute_worker_task(
        conn, config, task_id=task_id, client=client,
        metadata={"validation_scope": "parent", "prior_changed_files": ["pkg/prior.py"]},
        enforce_tool_loop=False,
    )

    assert result.changed_files == ["pkg/module.py", "pkg/prior.py"]
    payload = json.loads(read_artifact(config, conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()[0]))
    assert payload["changed_files"] == ["pkg/module.py", "pkg/prior.py"]
    assert payload["metadata"]["current_changed_files"] == ["pkg/module.py"]
    assert payload["metadata"]["lineage_changed_files"] == ["pkg/prior.py"]


def test_execute_worker_task_repairs_missing_context_bundle_before_run(conn, config):
    _copy_worker_prompt(config)
    _, task_id, context = create_ready_task_with_context(conn, config)
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (context["context_bundle_id"],)).fetchone()
    (config.root / artifact["content_ref"]).unlink()
    client = EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'repaired'\n"})

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=client,
        plan={"summary": "Change the module return value."},
        enforce_tool_loop=False,
    )

    run = get_worker_run(conn, result.worker_run_id)
    assert run["context_bundle_id"] != context["context_bundle_id"]
    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []


def test_execute_worker_task_async_records_invocation_and_result(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is updated"],
            }
        }
    )
    client = AsyncEditingClient(config.root, {"pkg/module.py": "def run():\n    return 'async'\n"}, content=content)

    result = asyncio.run(
        execute_worker_task_async(
            conn,
            config,
            task_id=task_id,
            client=client,
            plan={"summary": "Change the module return value asynchronously."},
            enforce_tool_loop=False,
        )
    )

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []
    assert result.model == "fake-async-worker"
    assert len(client.requests) == 1
    invocation = get_model_invocation_result(conn, result.model_invocation_ids[0])
    assert json.loads(invocation["metadata"])["execution_mode"] == "async"
    assert invocation["model"] == "fake-async-worker"


def test_execute_worker_task_async_repairs_missing_context_bundle_before_run(conn, config):
    _copy_worker_prompt(config)
    _, task_id, context = create_ready_task_with_context(conn, config)
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (context["context_bundle_id"],)).fetchone()
    (config.root / artifact["content_ref"]).unlink()
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is updated"],
            }
        }
    )
    client = AsyncEditingClient(config.root, {"pkg/module.py": "def run():\n    return 'async repaired'\n"}, content=content)

    result = asyncio.run(
        execute_worker_task_async(
            conn,
            config,
            task_id=task_id,
            client=client,
            plan={"summary": "Change the module return value asynchronously."},
            enforce_tool_loop=False,
        )
    )

    run = get_worker_run(conn, result.worker_run_id)
    assert run["context_bundle_id"] != context["context_bundle_id"]
    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []


def test_execute_worker_task_async_runs_supervised_tool_loop(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    tool_content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'async tool'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is updated"],
                "notes": "Requested an async supervised write.",
            },
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is updated"],
                "notes": "Async tool execution completed.",
            },
        }
    )
    client = AsyncToolRequestClient(tool_content, final_content)

    result = asyncio.run(
        execute_worker_task_async(
            conn,
            config,
            task_id=task_id,
            client=client,
            enforce_tool_loop=True,
        )
    )

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []
    assert len(result.model_invocation_ids) == 2
    assert len(client.requests) == 2
    assert json.loads(client.requests[1].prompt)["tool_loop"]["tool_traces"][0]["summary"] == "wrote pkg/module.py"
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'async tool'\n"
    run = get_worker_run(conn, result.worker_run_id)
    assert len(run["tool_request_ids"]) == 1
    traces = list_trace_events(conn, tool_execution_id=run["tool_request_ids"][0])
    tool_traces = [trace for trace in traces if trace["event_type"].startswith("tool.execution.")]
    assert [trace["metadata"]["execution_mode"] for trace in tool_traces] == ["async", "async"]


def test_execute_worker_task_prompts_with_scoped_context_and_discovery_contract(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_applicable",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is updated"],
                "deliverables": [
                    {
                        "id": "D1",
                        "type": "no_change_decision",
                        "description": "Inspect prompt contract only.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [{"type": "prose_artifact", "ref": "prompt inspected", "status": "passed"}],
                    }
                ],
            },
        }
    )
    client = ToolRequestClient(content)

    execute_worker_task(conn, config, task_id=task_id, client=client)

    prompt = json.loads(client.requests[0].prompt)
    assert prompt["context_bundle"]["scope"] == "scoped_for_worker_prompt"
    assert prompt["context_bundle"]["full_context_available_via"] == "code_intelligence_query"
    assert prompt["context_bundle"]["starting_points"]["primary_paths"]
    assert "standalone task locating files" in prompt["context_bundle"]["starting_points"]["purpose"]
    assert prompt["discovery_contract"]["file_location_policy"]["source"] == "context_bundle.starting_points"
    assert "Do not treat locating files as a standalone deliverable" in prompt["discovery_contract"]["file_location_policy"]["rule"]
    assert prompt["discovery_contract"]["read_file_budget"]["max_requests"] == MAX_WORKER_READ_FILE_REQUESTS
    assert prompt["discovery_contract"]["read_file_budget"]["status"] == "available"
    assert "code_intelligence_query" in prompt["tool_request_contract"]["schemas"]
    assert "code_intelligence_query" in prompt["tool_request_contract"]["shape"][0]["tool_name"]


def test_execute_worker_task_records_client_exception_as_failed_result(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)

    result = execute_worker_task(conn, config, task_id=task_id, client=FailingClient())

    assert result.changed_files == []
    assert result.failures == ["worker model exited with code 1"]
    invocation = get_model_invocation_result(conn, result.model_invocation_ids[0])
    assert invocation["error_class"] == "transport_error"
    trace_events = list_trace_events(conn, model_invocation_id=result.model_invocation_ids[0])
    assert [event["event_type"] for event in trace_events] == [
        "model.invocation.requested",
        "model.invocation.started",
        "execution.snapshot",
        "execution.snapshot",
        "model.invocation.failed",
    ]
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (invocation["stderr_ref"],)).fetchone()
    assert "RuntimeError: codex missing" in read_artifact(config, artifact["content_ref"])


def test_execute_worker_task_records_model_call_heartbeat_snapshots(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    client = SlowEditingClient(config.root, {"pkg/module.py": "def run():\n    return 'slow'\n"}, delay_seconds=0.04)

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=client,
        plan={"summary": "Change the module return value."},
        enforce_tool_loop=False,
        metadata={
            "model_timeout_seconds": 10,
            "model_heartbeat_seconds": 0.01,
            "model_fast": "fast-model",
            "model_balanced": "balanced-model",
            "model_deep": "deep-model",
        },
    )

    trace_events = list_trace_events(conn, model_invocation_id=result.model_invocation_ids[0])
    snapshots = [event for event in trace_events if event["event_type"] == "execution.snapshot"]
    running_snapshots = [event for event in snapshots if event["status"] == "running"]
    assert running_snapshots
    assert running_snapshots[0]["metadata"]["model_remaining_seconds"] < 10
    assert running_snapshots[0]["metadata"]["estimated_prompt_tokens"]
    assert running_snapshots[0]["metadata"]["selected_model"] == "balanced-model"
    assert snapshots[-1]["status"] == "finished"


def test_execute_worker_task_prompt_includes_concrete_tool_schemas(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "blocked",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "stop",
            },
        }
    )

    client = ToolRequestClient(content)
    execute_worker_task(conn, config, task_id=task_id, client=client)

    prompt = json.loads(client.requests[0].prompt)
    schemas = prompt["tool_request_contract"]["schemas"]
    assert schemas["edit_file"]["required_arguments"] == {
        "path": "asec/example.py",
        "old": "exact current text to replace",
        "new": "replacement text",
    }
    assert schemas["test_command"]["required_arguments"]["command"] == [
        ".venv/bin/python",
        "-m",
        "pytest",
        "tests/test_example.py",
    ]
    coverage = prompt["repo_regression_benchmarks"]["coverage"]
    assert coverage["command"] == [
        ".venv/bin/python",
        "-m",
        "pytest",
        "--cov=asec",
        "--cov-report=term-missing:skip-covered",
        "-q",
    ]
    assert coverage["measured_package"] == "asec"
    assert coverage["minimum_percent"] == 88
    assert coverage["timeout_seconds"] == 120
    assert coverage["prompts_excluded"] is True
    assert coverage["created_by"] == "engineering_lead"
    assert coverage["lifecycle"] == "initial_scaffolding"


def test_execute_worker_task_rejects_outside_repo_write_tool_request(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    outside_path = f"../outside-{task_id}.txt"
    content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": outside_path, "content": "nope\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "blocked",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Requested an unsafe write.",
            },
        }
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=ToolRequestClient(content))

    assert result.changed_files == []
    assert result.failures == [f"tool request 0 attempted non-read-only access outside project root: {outside_path}"]
    assert not (config.root.parent / f"outside-{task_id}.txt").exists()
    run = get_worker_run(conn, result.worker_run_id)
    assert run["tool_request_ids"] == []


def test_execute_worker_task_rejects_outside_repo_test_working_directory(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "test_command",
                    "arguments": {"command": ["pytest", "tests"]},
                    "working_directory": "../",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "blocked",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Requested an unsafe test command.",
            },
        }
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=ToolRequestClient(content))

    assert result.changed_files == []
    assert result.failures == ["tool request 0 attempted non-read-only access outside project root: ../"]
    run = get_worker_run(conn, result.worker_run_id)
    assert run["tool_request_ids"] == []


def test_execute_worker_task_reports_test_command_allowlist_as_tool_policy_blocker(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "test_command",
                    "arguments": {"command": ["npm", "test"], "timeout_seconds": 30},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": ["npm test"],
                "test_status": "blocked",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Need frontend test execution.",
            },
        }
    )
    client = ToolRequestClient(content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client, max_tool_rounds=3)

    assert len(client.requests) == 1
    assert len(result.failures) == 1
    assert result.failures[0].startswith("tool_policy_blocker:")
    assert "test_command is not in the configured allowlist" in result.failures[0]


def test_execute_worker_task_rejects_direct_edits_when_tool_loop_is_enforced(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'direct'\n"}),
    )

    assert result.changed_files == []
    assert result.failures == [
        "worker modified workspace directly instead of using supervised tool requests: pkg/module.py",
    ]


def test_execute_worker_task_falls_back_when_worktree_isolation_has_non_git_root(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    client = ToolRequestClient(
        json.dumps(
            {
                "tool_execution_requests": [],
                "worker_result": {
                    "tests_run": [],
                    "test_status": "not_applicable",
                    "failures": [],
                    "acceptance_criteria_coverage": ["worker module inspected"],
                    "notes": "No changes required.",
                },
            }
        )
    )

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=client,
        isolate_worktree=True,
    )

    assert result.changed_files == []
    assert result.failures == []
    assert client.requests[0].metadata["worktree_isolated"] == "False"
    assert get_task(conn, task_id)["status"] == "needs_review"
    invocation = get_model_invocation_result(conn, result.model_invocation_ids[0])
    assert invocation["error_class"] == "none"


def _copy_worker_prompt(config):
    source_prompt = Path(__file__).resolve().parents[2] / "prompts" / "general_software_engineer.md"
    (config.prompts_dir / "general_software_engineer.md").write_text(
        source_prompt.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
