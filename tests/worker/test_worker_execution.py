import asyncio
import json
import subprocess
from pathlib import Path

import pytest

from asec.monitoring.artifacts import read_artifact
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.model_clients.invocations import get_model_invocation_result
from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task, get_task
from asec.tracing import list_trace_events
from asec.worker.tool_contracts import MAX_WORKER_READ_FILE_REQUESTS
from asec.worker.tool_loop import tool_failure_message
from asec.worker.execution_results import ToolTrace
from asec.worker.worker_execution import execute_worker_task, execute_worker_task_async
from asec.tools.results import ToolExecutionResult
from asec.worker.workers import get_worker_run
from tests.worker.test_workers import create_ready_task_with_context


def test_tool_failure_message_preserves_underlying_command_output():
    message = tool_failure_message(
        "request-1",
        ToolExecutionResult(
            exit_code=1,
            stdout="TypeError: fetchExcelTypes is not a function",
            stderr="",
            summary="command failed",
            error_class="command_failed",
            duration_ms=12,
        ),
    )

    assert "TypeError: fetchExcelTypes is not a function" in message
    assert "exit_code=1" in message


class EditingClient:
    def __init__(self, root: Path, edits: dict[str, str], *, exit_code: int = 0, content: str | None = None) -> None:
        self.root = root
        self.edits = edits
        self.exit_code = exit_code
        self.content = content or "Updated implementation and noted pending tests."
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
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


class FailingClient:
    def complete(self, request: ModelRequest) -> ModelResponse:
        raise RuntimeError("codex missing")


class ToolRequestClient:
    def __init__(self, *contents: str) -> None:
        self.contents = list(contents)
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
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

    async def complete_async(self, request: ModelRequest) -> ModelResponse:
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

    async def complete_async(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        if len(self.requests) <= len(self.contents):
            content = self.contents[len(self.requests) - 1]
        else:
            content = self.contents[-1]
        return ModelResponse(content=content, exit_code=0, model="fake-async-worker")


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


def test_execute_worker_task_preserves_structured_worker_result_summary(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is updated"],
                "deliverables": [
                    {
                        "id": "D1",
                        "type": "code_change",
                        "description": "Update worker module behavior.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [
                            {"type": "changed_file", "ref": "pkg/module.py", "status": "passed"},
                            {
                                "type": "test_result",
                                "ref": "pytest tests/test_worker_execution.py",
                                "status": "passed",
                            },
                        ],
                    }
                ],
                "notes": "Implementation completed with focused test evidence.",
            }
        }
    )
    client = EditingClient(
        config.root,
        {"pkg/module.py": "def run():\n    return 'updated'\n"},
        content=content,
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["tests_run"] == ["pytest tests/test_worker_execution.py"]
    assert payload["test_status"] == "passed"
    assert payload["acceptance_criteria_coverage"] == ["worker module is updated"]
    assert payload["deliverables"][0]["id"] == "D1"
    assert payload["deliverables"][0]["status"] == "satisfied"
    assert payload["notes"] == "Implementation completed with focused test evidence."


def test_execute_worker_task_blocks_satisfied_file_change_deliverable_without_changed_files(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["coverage tooling was updated"],
                "deliverables": [
                    {
                        "id": "D1",
                        "type": "tooling_change",
                        "description": "Add coverage command wiring.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [
                            {"type": "test_result", "ref": "pytest tests/test_worker_execution.py", "status": "passed"}
                        ],
                    }
                ],
                "notes": "Claimed a tooling change without making one.",
            }
        }
    )
    client = EditingClient(config.root, {}, content=content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    assert result.changed_files == []
    assert any("result_contract_error" in failure for failure in result.failures)
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "blocked"
    assert payload["deliverables"][0]["status"] == "unsatisfied"
    assert payload["deliverables"][0]["evidence"][-1]["type"] == "result_contract"


def test_execute_worker_task_requires_matching_changed_file_evidence_for_file_change_deliverable(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is updated"],
                "deliverables": [
                    {
                        "id": "D1",
                        "type": "code_change",
                        "description": "Update worker module behavior.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [
                            {"type": "test_result", "ref": "pytest tests/test_worker_execution.py", "status": "passed"}
                        ],
                    }
                ],
                "notes": "Implementation completed but omitted changed_file evidence.",
            }
        }
    )
    client = EditingClient(
        config.root,
        {"pkg/module.py": "def run():\n    return 'updated'\n"},
        content=content,
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == [
        "result_contract_error: deliverable D1 claimed satisfied code_change "
        "without changed_file evidence matching recorded changed files"
    ]
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "blocked"
    assert payload["deliverables"][0]["status"] == "unsatisfied"


def test_execute_worker_task_preserves_structured_report_details(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_plan": {
                "risks": ["Model-call helper changes can affect replay and live modes."],
                "deferred": ["Architecture drift checks wait for clean dogfood iterations."],
            },
            "maintainability_readability_review": {
                "file_placement_rationale": ["Model-call helpers stay under tests/model_calls."],
                "single_use_helpers_reviewed": ["No new single-use helper was introduced."],
            },
            "execution_notes": [
                "Domain-layout test exceptions are currently embedded inline.",
                "Worker-review replay records need schema-aligned maintainability fields.",
            ],
            "worker_result": {
                "tests_run": ["pytest tests/model_calls/test_worker_review_model_calls.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["reported bounded improvements"],
                "notes": "Analysis-only synthesis completed.",
                "findings": ["Worker result artifact dropped detailed synthesis notes."],
                "recommendations": ["Persist structured report details in worker result artifacts."],
                "follow_up_recommendations": [
                    {
                        "title": "Strengthen worker result reporting",
                        "owned_paths": ["asec/worker", "tests/worker"],
                    }
                ],
                "deferred_themes": ["Architecture drift review", "Benchmarking"],
                "unresolved_questions": ["Should full transcripts remain ignored artifacts only?"],
            },
        }
    )
    client = EditingClient(config.root, {}, content=content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    structured = payload["structured_report"]
    assert structured["execution_notes"] == [
        "Domain-layout test exceptions are currently embedded inline.",
        "Worker-review replay records need schema-aligned maintainability fields.",
    ]
    assert structured["maintainability_readability_review"]["file_placement_rationale"] == [
        "Model-call helpers stay under tests/model_calls."
    ]
    assert structured["plan_deferred"] == ["Architecture drift checks wait for clean dogfood iterations."]
    assert structured["worker_findings"] == ["Worker result artifact dropped detailed synthesis notes."]
    assert structured["worker_recommendations"] == [
        "Persist structured report details in worker result artifacts."
    ]
    assert structured["follow_up_recommendations"][0]["title"] == "Strengthen worker result reporting"
    assert structured["deferred_themes"] == ["Architecture drift review", "Benchmarking"]
    assert structured["unresolved_questions"] == ["Should full transcripts remain ignored artifacts only?"]


def test_execute_worker_task_uses_project_repo_path_for_supervised_tools(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)
    content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'external'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["external repo module is updated"],
                "notes": "Requested supervised write in target repo.",
            },
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_applicable",
                "failures": [],
                "acceptance_criteria_coverage": ["external repo module is updated"],
                "notes": "Done.",
            },
        }
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=ToolRequestClient(content, final_content))

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []
    assert (repo / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'external'\n"
    assert not (config.root / "pkg" / "module.py").exists()


def test_execute_worker_task_sets_model_working_directory_to_project_repo_path(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)
    client = ToolRequestClient(
        json.dumps(
            {
                "tool_execution_requests": [],
                "worker_result": {
                    "tests_run": [],
                    "test_status": "not_applicable",
                    "failures": [],
                    "acceptance_criteria_coverage": ["external repo module inspected"],
                    "notes": "No changes needed.",
                },
            }
        )
    )

    execute_worker_task(conn, config, task_id=task_id, client=client)

    assert client.requests[0].working_directory == str(repo.resolve())


def test_execute_worker_task_detects_direct_edits_in_project_repo_path(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(repo, {"pkg/module.py": "def run():\n    return 'direct'\n"}),
    )

    assert result.changed_files == []
    assert result.failures == [
        "worker modified workspace directly instead of using supervised tool requests: pkg/module.py",
    ]
    assert (repo / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'direct'\n"


def test_execute_worker_task_blocks_project_root_edits_during_isolated_tool_loop(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _init_git_repo(repo)
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(repo, {"pkg/module.py": "def run():\n    return 'wrong-root'\n"}),
        isolate_worktree=True,
    )

    assert result.changed_files == []
    assert result.failures == [
        "worker modified project root outside isolated worktree: pkg/module.py",
    ]


def test_execute_worker_task_async_blocks_project_root_edits_during_isolated_tool_loop(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _init_git_repo(repo)
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)

    result = asyncio.run(
        execute_worker_task_async(
            conn,
            config,
            task_id=task_id,
            client=AsyncEditingClient(repo, {"pkg/module.py": "def run():\n    return 'wrong-root'\n"}),
            isolate_worktree=True,
        )
    )

    assert result.changed_files == []
    assert result.failures == [
        "worker modified project root outside isolated worktree: pkg/module.py",
    ]


def test_execute_worker_task_allows_no_change_when_worker_reports_passing_evidence(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is already updated"],
                "notes": "Existing implementation already satisfies the task.",
            }
        }
    )
    client = EditingClient(config.root, {}, content=content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    assert result.changed_files == []
    assert result.failures == []
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "passed"
    assert payload["failures"] == []


def test_execute_worker_task_allows_no_change_selection_result(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["selected a bounded extraction target"],
                "notes": "Selection-only slice complete; no code changed.",
            }
        }
    )
    client = ToolRequestClient(content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client)

    assert result.changed_files == []
    assert result.failures == []
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "not_run"
    assert payload["acceptance_criteria_coverage"] == ["selected a bounded extraction target"]


def test_execute_worker_task_preserves_structured_blocker_report(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    blocker_report = {
        "blocker_type": "broken_tool",
        "blocked_on": "edit_file returned an invalid patch error",
        "evidence": ["tool trace reported patch parse failure"],
        "why_worker_cannot_continue": "The worker cannot complete the edit through approved tools.",
        "recommended_repair": "Repair the edit tool patch parser.",
        "suggested_task_candidate": {
            "title": "Repair edit tool patch parsing",
            "goal": "Allow worker edit requests to apply valid patches.",
            "owner_role": "platform",
            "owned_paths": ["asec/tools"],
            "acceptance_criteria": ["edit tool accepts valid patch requests"],
            "test_expectations": ["pytest tests/test_tools.py"],
            "dependencies": [],
            "required_capabilities": [],
            "risk_notes": ["tool repair affects worker execution"],
        },
    }
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": [],
                "test_status": "blocked",
                "failures": ["edit tool patch parser failed"],
                "acceptance_criteria_coverage": [],
                "notes": "Blocked by a broken approved tool.",
                "blocker_report": blocker_report,
            }
        }
    )
    client = EditingClient(config.root, {}, content=content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "blocked"
    assert payload["blocker_report"] == blocker_report


def test_execute_worker_task_allows_blocker_report_without_tool_requests(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    blocker_report = {
        "blocker_type": "missing_owned_path",
        "blocked_on": "asec/worker_blockers.py",
        "evidence": ["task owned_paths omit the required new module"],
        "why_worker_cannot_continue": "The worker cannot create the focused module inside the task boundary.",
        "recommended_repair": "Add the focused module path to owned_paths.",
        "suggested_task_candidate": {
            "title": "Add focused worker blocker module",
            "goal": "Move worker blocker conversion into a focused module.",
            "owner_role": "platform",
            "owned_paths": ["asec/workers.py", "asec/worker_blockers.py", "tests/test_workers.py"],
            "acceptance_criteria": ["blocker conversion lives in the focused module"],
            "test_expectations": ["pytest tests/test_workers.py"],
            "dependencies": [],
            "required_capabilities": ["filesystem_write", "pytest"],
            "risk_notes": ["preserve existing behavior"],
        },
    }
    content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "blocked",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Blocked by missing owned path.",
                "blocker_report": blocker_report,
            },
        }
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=ToolRequestClient(content))

    assert "worker output did not include supervised tool requests" not in result.failures
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["blocker_report"] == blocker_report
    assert "worker output did not include supervised tool requests" not in payload["failures"]


def test_execute_worker_task_ignores_empty_placeholder_blocker_report(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module already satisfies criteria"],
                "notes": "Verified no changes needed.",
                "blocker_report": {
                    "blocker_type": "",
                    "blocked_on": "",
                    "evidence": [],
                    "why_worker_cannot_continue": "",
                    "recommended_repair": "",
                    "suggested_task_candidate": {
                        "title": "",
                        "goal": "",
                        "owner_role": "",
                        "owned_paths": [],
                        "acceptance_criteria": [],
                        "test_expectations": [],
                        "dependencies": [],
                        "required_capabilities": [],
                        "risk_notes": [],
                    },
                },
            },
        }
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=ToolRequestClient(content))

    assert result.failures == []
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["blocker_report"] is None


def test_execute_worker_task_reports_out_of_scope_changes(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    client = EditingClient(
        config.root,
        {
            "pkg/module.py": "def run():\n    return 'updated'\n",
            "docs/rogue.md": "# Out of scope\n",
        },
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    assert result.changed_files == ["pkg/module.py"]
    assert result.out_of_scope_changes == ["docs/rogue.md"]
    assert result.failures == ["worker modified paths outside task ownership: docs/rogue.md"]

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["failures"] == ["worker modified paths outside task ownership: docs/rogue.md"]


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


def test_execute_worker_task_enforces_phase4_tool_requests(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    tool_content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'via tool'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is updated"],
                "notes": "Requested a supervised write.",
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
                "notes": "Tool execution completed.",
            },
        }
    )

    client = ToolRequestClient(tool_content, final_content)
    result = execute_worker_task(conn, config, task_id=task_id, client=client)

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []
    assert len(result.model_invocation_ids) == 2
    assert len(client.requests) == 2
    assert json.loads(client.requests[1].prompt)["tool_loop"]["tool_traces"][0]["summary"] == "wrote pkg/module.py"
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'via tool'\n"

    run = get_worker_run(conn, result.worker_run_id)
    assert len(run["tool_request_ids"]) == 1
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["tool_request_ids"] == run["tool_request_ids"]


def test_execute_worker_task_synthesizes_small_bugfix_completion_after_passing_tools(conn, config, monkeypatch):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/validation.json", "content": "{\"status\": \"passed\"}\n"},
                    "working_directory": ".",
                },
                {
                    "tool_name": "test_command",
                    "arguments": {"command": ["python", "-m", "json.tool", "pkg/validation.json"]},
                    "working_directory": ".",
                },
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Requested supervised edit and validation.",
            },
        }
    )
    tool_trace = ToolTrace(
        request_id="tool-1",
        tool_name="write_file",
        arguments={"path": "pkg/validation.json", "content": "{\"status\": \"passed\"}\n"},
        working_directory=".",
        status="succeeded",
        exit_code=0,
        summary="wrote pkg/validation.json",
    )
    test_trace = ToolTrace(
        request_id="tool-2",
        tool_name="test_command",
        arguments={"command": ["python", "-m", "json.tool", "pkg/validation.json"]},
        working_directory=".",
        status="succeeded",
        exit_code=0,
        summary="json validation passed",
    )

    def fake_execute_reported_tool_requests(*args, **kwargs):
        (config.root / "pkg" / "validation.json").write_text("{\"status\": \"passed\"}\n", encoding="utf-8")
        return [], [], [tool_trace, test_trace]

    monkeypatch.setattr(
        "asec.worker.worker_execution.execute_reported_tool_requests",
        fake_execute_reported_tool_requests,
    )

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=ToolRequestClient(content),
        metadata={"worker_team_task_metadata": {"decomposition_source": "direct_small_task"}},
    )

    assert len(result.model_invocation_ids) == 1
    assert result.changed_files == ["pkg/validation.json"]
    assert result.failures == []
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "passed"
    assert payload["tests_run"] == ["python -m json.tool pkg/validation.json"]
    assert payload["notes"].startswith("Supervisor synthesized completion")


def test_execute_worker_task_retries_missing_owned_file_read_as_create_file_feedback(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    discovery = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "code_intelligence_query",
                    "arguments": {"kind": "summary", "path": "pkg"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Inspecting the repository structure.",
            },
        }
    )
    missing_read = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "read_file",
                    "arguments": {"path": "pkg/new_module.py"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Inspecting the target file.",
            },
        }
    )
    create_file = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/new_module.py", "content": "VALUE = 'created'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["new module is created"],
                "notes": "Creating the missing owned file.",
            },
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["new module is created"],
                "notes": "Done.",
            },
        }
    )

    client = ToolRequestClient(discovery, missing_read, create_file, final_content)
    result = execute_worker_task(conn, config, task_id=task_id, client=client, max_tool_rounds=3)

    assert result.changed_files == ["pkg/new_module.py"]
    assert result.failures == []
    assert len(client.requests) == 4
    second_prompt = json.loads(client.requests[2].prompt)
    missing_trace = next(
        trace for trace in second_prompt["tool_loop"]["tool_traces"] if trace["error_class"] == "file_not_found"
    )
    assert missing_trace["error_class"] == "file_not_found"
    assert missing_trace["status"] == "failed"
    assert missing_trace["policy_outcome"]["kind"] == "retryable_block"
    assert missing_trace["policy_outcome"]["owner"] == "tool_executor"
    assert "write_file" in missing_trace["correction"]
    assert (config.root / "pkg" / "new_module.py").read_text(encoding="utf-8") == "VALUE = 'created'\n"


def test_execute_worker_task_counts_only_edit_attempts_against_tool_loop_limit(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    read_one = json.dumps(
        {
            "tool_execution_requests": [
                {"tool_name": "read_file", "arguments": {"path": "pkg/module.py"}, "working_directory": "."}
            ],
            "worker_result": {"tests_run": [], "test_status": "not_run", "failures": [], "notes": "read one"},
        }
    )
    read_two = json.dumps(
        {
            "tool_execution_requests": [
                {"tool_name": "read_file", "arguments": {"path": "pkg/module.py", "start_line": 1}, "working_directory": "."}
            ],
            "worker_result": {"tests_run": [], "test_status": "not_run", "failures": [], "notes": "read two"},
        }
    )
    write_once = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'edited'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["module changed"],
            },
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["module changed"],
                "notes": "done",
            },
        }
    )

    client = ToolRequestClient(read_one, read_two, write_once, final_content)
    result = execute_worker_task(conn, config, task_id=task_id, client=client, max_tool_rounds=1)

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []
    assert len(client.requests) == 4
    final_prompt = json.loads(client.requests[-1].prompt)
    assert final_prompt["tool_loop"]["edit_attempts_used"] == 1
    assert final_prompt["tool_loop"]["max_edits"] == 1


def test_execute_worker_task_executes_prefix_when_model_batch_exceeds_edit_budget(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    oversized_batch = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "FIRST = True\n"},
                    "working_directory": ".",
                },
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/second.py", "content": "SECOND = True\n"},
                    "working_directory": ".",
                },
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "notes": "The supervisor must execute the requested writes.",
            },
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "blocked",
                "failures": [],
                "notes": "Stop after the supervisor reports the deferred request.",
            },
        }
    )

    client = ToolRequestClient(oversized_batch, final_content)
    result = execute_worker_task(conn, config, task_id=task_id, client=client, max_tool_rounds=1)

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == ["1 supervised tool request(s) deferred after the edit budget was exhausted"]
    assert len(client.requests) == 2
    second_prompt = json.loads(client.requests[1].prompt)
    deferred_trace = second_prompt["tool_loop"]["tool_traces"][-1]
    assert deferred_trace["tool_name"] == "worker_edit_budget"
    assert deferred_trace["status"] == "deferred"
    assert deferred_trace["error_class"] == "edit_budget_exhausted"
    assert (config.root / "pkg/module.py").read_text(encoding="utf-8") == "FIRST = True\n"
    assert not (config.root / "pkg/second.py").exists()


def test_execute_worker_task_blocks_broad_read_for_narrow_internal_task(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    discovery = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "code_intelligence_query",
                    "arguments": {"kind": "summary", "path": "pkg"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Inspecting the repository structure.",
            },
        }
    )
    broad_read = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "read_file",
                    "arguments": {"path": "pkg/module.py", "start_line": 1, "end_line": 80},
                    "working_directory": ".",
                }
            ],
            "worker_result": {"tests_run": [], "test_status": "not_run", "failures": [], "notes": "read broad"},
        }
    )
    focused_read = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "read_file",
                    "arguments": {"path": "pkg/module.py", "start_line": 1, "end_line": 4},
                    "working_directory": ".",
                }
            ],
            "worker_result": {"tests_run": [], "test_status": "not_run", "failures": [], "notes": "read focused"},
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_applicable",
                "failures": [],
                "acceptance_criteria_coverage": ["class declaration located"],
                "notes": "Done.",
            },
        }
    )
    plan = {
        "mode": "worker_team_internal_task",
        "team_task": {
            "id": "team-task-1",
            "title": "Locate class declaration only",
            "goal": "Confirm only the class declaration location; do not inspect model bodies.",
                "owned_paths": ["pkg"],
                "acceptance_criteria": ["class declaration location is confirmed only"],
                "test_expectations": [],
                "metadata": {
                    "read_policy": {
                        "mode": "focused",
                        "max_read_lines": 20,
                    }
                },
            },
        }

    client = ToolRequestClient(discovery, broad_read, focused_read, final_content)
    result = execute_worker_task(conn, config, task_id=task_id, client=client, plan=plan)

    assert result.failures == []
    assert len(client.requests) == 4
    second_prompt = json.loads(client.requests[2].prompt)
    blocked_trace = next(
        trace for trace in second_prompt["tool_loop"]["tool_traces"] if trace["error_class"] == "tool_contract_error"
    )
    assert blocked_trace["status"] == "schema_invalid"
    assert blocked_trace["error_class"] == "tool_contract_error"
    assert blocked_trace["policy_outcome"]["kind"] == "request_changes"
    assert blocked_trace["policy_outcome"]["owner"] == "worker_team"
    assert "violates narrow read scope" in blocked_trace["summary"]
    assert "smallest start_line/end_line" in blocked_trace["correction"]


def test_execute_worker_task_limits_raw_file_reads(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    read_requests = [
        {"tool_name": "read_file", "arguments": {"path": "pkg/module.py"}, "working_directory": "."}
        for _ in range(MAX_WORKER_READ_FILE_REQUESTS + 1)
    ]
    content = json.dumps(
        {
            "tool_execution_requests": read_requests,
            "worker_result": {"tests_run": [], "test_status": "not_run", "failures": [], "notes": "too many reads"},
        }
    )

    client = ToolRequestClient(content)
    result = execute_worker_task(conn, config, task_id=task_id, client=client)

    assert any("worker read_file request limit reached" in failure for failure in result.failures)
    run = get_worker_run(conn, result.worker_run_id)
    assert run["tool_request_ids"] == []


def test_execute_worker_task_requires_code_intelligence_before_raw_reads(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "tool_execution_requests": [
                {"tool_name": "read_file", "arguments": {"path": "pkg/module.py"}, "working_directory": "."}
            ],
            "worker_result": {"tests_run": [], "test_status": "not_run", "failures": [], "notes": "needs context"},
        }
    )
    client = ToolRequestClient(content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client)

    assert any("before code_intelligence_query" in failure for failure in result.failures)
    run = get_worker_run(conn, result.worker_run_id)
    assert run["tool_request_ids"] == []
    assert "code_intelligence_required" in json.loads(client.requests[1].prompt)["tool_loop"]["tool_traces"][0]["error_class"]


def test_execute_worker_task_allows_unlimited_code_intelligence_queries_before_completion(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    query_requests = [
        {
            "tool_name": "code_intelligence_query",
            "arguments": {"kind": "summary"},
            "working_directory": ".",
        }
        for _ in range(MAX_WORKER_READ_FILE_REQUESTS + 3)
    ]
    query_content = json.dumps(
        {
            "tool_execution_requests": query_requests,
            "worker_result": {"tests_run": [], "test_status": "not_run", "failures": [], "notes": "query context"},
        }
    )
    final_content = json.dumps(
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
                        "description": "Context was inspected.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [{"type": "tool_result", "ref": "code_intelligence_query", "status": "passed"}],
                    }
                ],
                "notes": "done",
            },
        }
    )

    client = ToolRequestClient(query_content, final_content)
    result = execute_worker_task(conn, config, task_id=task_id, client=client)

    assert result.failures == []
    run = get_worker_run(conn, result.worker_run_id)
    assert len(run["tool_request_ids"]) == MAX_WORKER_READ_FILE_REQUESTS + 3
    second_prompt = json.loads(client.requests[1].prompt)
    assert second_prompt["discovery_contract"]["read_file_budget"]["used"] == 0
    assert all(trace["tool_name"] == "code_intelligence_query" for trace in second_prompt["tool_loop"]["tool_traces"])


def test_execute_worker_task_retries_invalid_tool_contract_with_schema_feedback(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    invalid_content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "edit_file",
                    "arguments": {"path": "pkg/module.py", "instructions": "change return value"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "requested edit",
            },
        }
    )
    valid_content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "edit_file",
                    "arguments": {
                        "path": "pkg/module.py",
                        "old": "def run():\n    return None\n",
                        "new": "def run():\n    return 'fixed'\n",
                    },
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is updated"],
                "notes": "corrected edit",
            },
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is updated"],
                "notes": "done",
            },
        }
    )

    client = ToolRequestClient(invalid_content, valid_content, final_content)
    result = execute_worker_task(conn, config, task_id=task_id, client=client, max_tool_rounds=3)

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []
    assert len(client.requests) == 3
    second_prompt = json.loads(client.requests[1].prompt)
    invalid_trace = second_prompt["tool_loop"]["tool_traces"][0]
    assert invalid_trace["error_class"] == "tool_contract_error"
    assert "edit_file" in invalid_trace["correction"]
    assert "old" in invalid_trace["correction"]
    assert "new" in invalid_trace["correction"]


def test_execute_worker_task_reports_unresolved_tool_contract_error_at_max_rounds(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    invalid_content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "test_command",
                    "arguments": {"command": "pytest tests/test_worker_execution.py"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "blocked",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "bad test command",
            },
        }
    )

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=ToolRequestClient(invalid_content, invalid_content),
        max_tool_rounds=2,
    )

    assert result.changed_files == []
    assert any("tool_contract_error" in failure for failure in result.failures)
    assert "worker tool loop reached max model rounds before completion" in result.failures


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


def test_execute_worker_task_prompt_marks_external_repo_coverage_unavailable(conn, config):
    _copy_worker_prompt(config)
    target_repo = config.root / "target_repo"
    (target_repo / "pkg").mkdir(parents=True)
    (target_repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("External Worker Project", "Desc", str(target_repo)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update external module",
            goal="Change external module behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["external module is updated"],
            test_expectations=["python -m pytest pkg"],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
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
    coverage = prompt["repo_regression_benchmarks"]["coverage"]
    assert coverage["command"] == []
    assert coverage["status"] == "repo_specific_command_required"
    assert coverage["measured_package"] is None
    assert "implement" in prompt["repo_regression_benchmarks"]["code_change_policy"]
    assert "allowlist approval" in prompt["repo_regression_benchmarks"]["code_change_policy"]
    assert "implement a scoped verification or coverage command" in prompt["result_expectation"]
    assert "metadata-only validation under .asec" in prompt["result_expectation"]
    assert "do not request bespoke python -c, shell, or inline assertion scripts" in prompt["result_expectation"]
    assert "test_command_policy" in prompt
    assert "arbitrary shell execution" in prompt["test_command_policy"]["forbidden"]
    assert prompt["task"]["test_expectations"] == ["python -m pytest pkg"]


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


def test_execute_worker_task_with_worktree_isolation_fallback_updates_external_non_git_repo(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)
    content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'external'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["external repo module is updated"],
                "notes": "Requested supervised write in target repo.",
            },
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_applicable",
                "failures": [],
                "acceptance_criteria_coverage": ["external repo module is updated"],
                "notes": "Done.",
            },
        }
    )
    client = ToolRequestClient(content, final_content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client, isolate_worktree=True)

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []
    assert client.requests[0].metadata["worktree_isolated"] == "False"
    assert (repo / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'external'\n"


def _copy_worker_prompt(config):
    source_prompt = Path(__file__).resolve().parents[2] / "prompts" / "general_software_engineer.md"
    (config.prompts_dir / "general_software_engineer.md").write_text(
        source_prompt.read_text(encoding="utf-8"),
        encoding="utf-8",
    )


def _create_ready_external_repo_task(conn, config, repo: Path):
    project_id = create_project(conn, config, ProjectCreate("External Worker Project", "Desc", str(repo)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update external worker module",
            goal="Change external worker module behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["external repo module is updated"],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    context = assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    return project_id, task_id, context


def _init_git_repo(repo: Path) -> None:
    subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, capture_output=True, text=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.email=asec-tests@example.com",
            "-c",
            "user.name=ASEC Tests",
            "commit",
            "-m",
            "initial",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
