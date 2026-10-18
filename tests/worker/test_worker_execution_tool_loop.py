import asyncio
import json
from pathlib import Path

from asec.monitoring.artifacts import read_artifact
from asec.worker.execution_results import ToolTrace
from asec.worker.tool_contracts import MAX_WORKER_READ_FILE_REQUESTS
from asec.worker.tool_loop import execute_reported_tool_requests
from asec.worker.workers import get_worker_run
from tests.worker.test_worker_execution import (
    ToolRequestClient,
    _copy_worker_prompt,
    execute_worker_task,
)
from tests.worker.test_workers import create_ready_task_with_context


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


def test_execute_worker_task_runs_final_validation_at_tool_round_cap(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    (config.root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (config.root / "tests").mkdir()
    (config.root / "tests" / "test_worker_module.py").write_text(
        "import sys\n"
        "from pathlib import Path\n\n"
        "sys.path.insert(0, str(Path(__file__).resolve().parents[1]))\n\n"
        "from pkg.module import run\n\n"
        "def test_worker_module_updated():\n"
        "    assert run() == 'updated'\n",
        encoding="utf-8",
    )
    conn.execute(
        "UPDATE tasks SET test_expectations = ? WHERE id = ?",
        (json.dumps([f"{Path.cwd() / '.venv' / 'bin' / 'pytest'} tests"]), task_id),
    )
    content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'updated'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Requested the implementation edit.",
            },
        }
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=ToolRequestClient(content), max_tool_rounds=1)

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []
    assert len(result.model_invocation_ids) == 1
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "passed"
    assert payload["tests_run"] == [f"{Path.cwd() / '.venv' / 'bin' / 'pytest'} tests"]
    assert payload["validation_obligations"][0]["status"] == "satisfied"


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
    result = execute_worker_task(conn, config, task_id=task_id, client=client, max_tool_rounds=4)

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


def test_execute_worker_task_enforces_max_tool_rounds_as_model_call_cap(conn, config):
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

    client = ToolRequestClient(read_one, read_two)
    result = execute_worker_task(conn, config, task_id=task_id, client=client, max_tool_rounds=1)

    assert result.changed_files == []
    assert result.failures == [
        "tool request 0 attempted read_file before code_intelligence_query; "
        "query code intelligence first to identify the relevant symbol or path",
        "worker tool loop reached max_tool_rounds before completion",
    ]
    assert len(client.requests) == 1
    invocation_rows = conn.execute(
        "SELECT metadata FROM model_invocation_results WHERE id IN ({})".format(
            ",".join("?" for _ in result.model_invocation_ids)
        ),
        result.model_invocation_ids,
    ).fetchall()
    assert [json.loads(row["metadata"])["tool_round"] for row in invocation_rows] == ["1"]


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
    assert result.failures == [
        "1 supervised tool request(s) deferred after the edit budget was exhausted",
        "worker tool loop reached max_tool_rounds before completion",
    ]
    assert len(client.requests) == 1
    invocation = conn.execute(
        "SELECT metadata FROM model_invocation_results WHERE id = ?",
        (result.model_invocation_ids[0],),
    ).fetchone()
    assert json.loads(invocation["metadata"])["tool_round"] == "1"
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
    result = execute_worker_task(conn, config, task_id=task_id, client=client, plan=plan, max_tool_rounds=4)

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


def test_execute_worker_task_allows_reading_failed_spec_after_test_trace(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    specs = config.root / "specs"
    specs.mkdir()
    (specs / "spec_config_merge.py").write_text(
        "def test_cli_applies_overlays_and_emits_sorted_json():\n    assert False\n",
        encoding="utf-8",
    )
    task = {
        "id": task_id,
        "project_id": project_id,
        "owned_paths": ["pkg"],
        "metadata": {},
    }

    request_ids, failures, traces = asyncio.run(
        execute_reported_tool_requests(
            conn,
            config,
            task=task,
            requests=[
                {
                    "tool_name": "read_file",
                    "arguments": {"path": "specs/spec_config_merge.py"},
                    "working_directory": ".",
                }
            ],
            actor="test",
            code_intelligence_used=False,
            allow_test_failure_reads=True,
        )
    )

    assert failures == []
    assert len(request_ids) == 1
    assert traces[0].tool_name == "read_file"
    assert traces[0].status == "succeeded"
    assert "test_cli_applies_overlays" in traces[0].stdout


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
    assert "worker tool loop reached max_tool_rounds before completion" in result.failures
