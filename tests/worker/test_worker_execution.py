import json
from pathlib import Path

from asec.monitoring.artifacts import read_artifact
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.model_clients.invocations import get_model_invocation_result
from asec.control.tasks import get_task
from asec.tracing import list_trace_events
from asec.worker.tool_contracts import MAX_WORKER_READ_FILE_REQUESTS
from asec.worker.worker_execution import execute_worker_task
from asec.worker.workers import get_worker_run
from tests.worker.test_workers import create_ready_task_with_context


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
        "model.invocation.finished",
    ]
    assert {event["worker_run_id"] for event in trace_events} == {result.worker_run_id}

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["changed_files"] == ["pkg/module.py"]
    assert payload["test_status"] == "not_run"
    assert payload["failures"] == []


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
    assert prompt["discovery_contract"]["read_file_budget"]["max_requests"] == MAX_WORKER_READ_FILE_REQUESTS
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


def test_execute_worker_task_retries_missing_owned_file_read_as_create_file_feedback(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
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

    client = ToolRequestClient(missing_read, create_file, final_content)
    result = execute_worker_task(conn, config, task_id=task_id, client=client, max_tool_rounds=3)

    assert result.changed_files == ["pkg/new_module.py"]
    assert result.failures == []
    assert len(client.requests) == 3
    second_prompt = json.loads(client.requests[1].prompt)
    missing_trace = second_prompt["tool_loop"]["tool_traces"][0]
    assert missing_trace["error_class"] == "file_not_found"
    assert missing_trace["status"] == "failed"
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


def test_execute_worker_task_records_worktree_setup_failure_as_failed_result(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'updated'\n"}),
        isolate_worktree=True,
    )

    assert result.changed_files == []
    assert result.failures == ["worker model exited with code 1"]
    assert get_task(conn, task_id)["status"] == "needs_review"
    invocation = get_model_invocation_result(conn, result.model_invocation_ids[0])
    assert invocation["error_class"] == "transport_error"
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (invocation["stderr_ref"],)).fetchone()
    assert "git worktree isolation requires" in read_artifact(config, artifact["content_ref"])


def _copy_worker_prompt(config):
    source_prompt = Path(__file__).resolve().parents[2] / "prompts" / "general_software_engineer.md"
    (config.prompts_dir / "general_software_engineer.md").write_text(
        source_prompt.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
