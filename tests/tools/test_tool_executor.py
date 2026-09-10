import asyncio
import json
import sys

import pytest

import asec.tools.adapters.test_command as test_command_adapter
from asec.monitoring.artifacts import now
from asec.monitoring.audit import list_events
from asec.code_intelligence import (
    assemble_task_context,
    get_codebase_map,
    list_code_files,
    list_codebase_maps,
    scan_codebase_map,
)
from asec.tools.locks import acquire_lock, list_locks
from asec.control.approvals import list_approvals
from asec.control.models import ProjectCreate, TaskCreate
from asec.tools.models import ToolRequestCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task
from asec.tools.executor import (
    approve_tool_request,
    create_tool_request,
    get_tool_request_trace,
    list_tool_request_summaries,
    run_tool_request,
    run_tool_request_async,
    ToolExecutionResult,
)
from asec.tools.allowlist import (
    approve_test_command_allowlist_request,
    command_key,
    list_test_command_allowlist_requests,
    normalize_command_paths,
    test_command_policy_denial_reason as command_policy_denial_reason,
)
from asec.tools.allowlist import ensure_test_command_allowlist_request
from asec.tools.adapters.command_runner import run_command_async
from asec.tools.execution import execute_tool_async
from asec.tools.storage.repositories.allowlist import get_open_test_command_allowlist_request
from asec.tracing import list_trace_events
from asec.worker.worker_subloops import create_worker_subloop


def test_dry_run_tool_succeeds(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "dry_run", {"x": 1}, "."),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 0
    assert json.loads(result.stdout) == {"x": 1}
    traces = list_trace_events(conn, tool_execution_id=request_id)
    assert [trace["event_type"] for trace in traces] == ["tool.execution.started", "tool.execution.finished"]
    assert {trace["source"] for trace in traces} == {"tool.executor"}
    assert traces[0]["metadata"]["tool_name"] == "dry_run"
    assert traces[0]["metadata"]["arguments_summary"] == {"x": 1}
    assert traces[1]["metadata"]["exit_code"] == 0
    assert traces[1]["metadata"]["error_class"] == "none"


def test_node_test_command_with_repository_prefix_is_allowlistable():
    command = ["npm", "--prefix", "frontend", "test", "--", "--watchAll=false", "src/App.test.js"]

    assert command_policy_denial_reason(command) is None


def test_direct_node_test_command_is_allowlistable():
    command = ["node", "--test", "tests/mobile/agenda.test.js", "tests/team-a/store.test.js"]

    assert command_policy_denial_reason(command) is None


def test_package_gate_command_is_builtin_validation(conn, config, monkeypatch):
    calls: list[tuple[list[str], object]] = []

    def fake_run(command, workdir, timeout, env=None):
        calls.append((command, workdir))
        return ToolExecutionResult(0, "ok", "", "command completed", None, 1)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": ["npm", "run", "gate:platform"]}, "."),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    assert calls == [(["npm", "run", "gate:platform"], config.root)]
    assert list_test_command_allowlist_requests(conn, status="requested") == []


def test_node_test_command_with_parent_prefix_remains_denied():
    command = ["npm", "--prefix", "../other-repo", "test"]

    assert "exact recognized" in (command_policy_denial_reason(command) or "")


def test_command_path_normalization_uses_repository_relative_script_path(tmp_path):
    repo_root = tmp_path / "repo"
    nested_root = repo_root / "excel_parcer"
    nested_root.mkdir(parents=True)

    assert normalize_command_paths(
        ["python", "manage.py", "test", "excel_parcer"],
        repo_root=repo_root,
        working_directory=nested_root,
    ) == ["python", "excel_parcer/manage.py", "test", "excel_parcer"]


def test_allowlist_matches_equivalent_repository_script_paths(conn, config, monkeypatch):
    calls = []

    def fake_run_command(command, workdir, timeout):
        calls.append((command, workdir))
        return ToolExecutionResult(0, "ok", "", "command completed", None, 4)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run_command)
    nested_root = config.root / "excel_parcer"
    nested_root.mkdir()
    (nested_root / "manage.py").write_text("# test fixture\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Repo Project", "Path normalization", str(config.root)))
    first_task_id = _ready_task_for_project(conn, config, project_id, "First command form")
    second_task_id = _ready_task_for_project(conn, config, project_id, "Second command form")
    first_request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": ["python", "manage.py", "test", "excel_parcer"]},
            "excel_parcer",
            task_id=first_task_id,
        ),
    )

    denied = run_tool_request(conn, config, first_request_id)
    allowlist_request_id = list_test_command_allowlist_requests(conn, status="requested")[0]["id"]
    approve_test_command_allowlist_request(conn, config, allowlist_request_id)
    second_request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": ["python", "excel_parcer/manage.py", "test", "excel_parcer"]},
            ".",
            task_id=second_task_id,
        ),
    )

    allowed = run_tool_request(conn, config, second_request_id)

    assert denied.error_class == "permission_denied"
    assert allowed.exit_code == 0
    assert len(calls) == 1


def test_async_command_runner_executes_subprocess(tmp_path):
    result = asyncio.run(
        run_command_async([sys.executable, "-c", "print('async-ok')"], cwd=tmp_path, timeout=10)
    )

    assert result.exit_code == 0
    assert result.stdout.strip() == "async-ok"
    assert result.error_class == "none"


def test_async_command_runner_reports_timeout(tmp_path):
    result = asyncio.run(
        run_command_async([sys.executable, "-c", "import time; time.sleep(1)"], cwd=tmp_path, timeout=1)
    )

    assert result.exit_code == 1
    assert result.error_class == "timeout"
    assert result.summary == "command timed out"


def test_tool_result_rerun_replaces_existing_result(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "dry_run", {"x": 1}, "."),
    )

    run_tool_request(conn, config, request_id)
    run_tool_request(conn, config, request_id)

    rows = conn.execute("SELECT * FROM tool_results WHERE tool_request_id = ?", (request_id,)).fetchall()
    assert len(rows) == 1
    assert rows[0]["result_summary"] == "dry run validated"


def test_test_command_allowlist_denial_is_permission_error(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": ["npm", "start"]}, "."),
    )

    result = run_tool_request(conn, config, request_id)
    trace = get_tool_request_trace(conn, request_id)

    assert result.exit_code == 1
    assert result.error_class == "permission_denied"
    assert "test_command is not in the configured allowlist" in result.stderr
    assert "allowlist_request_id=" in result.stderr
    assert trace["result"]["error_class"] == "permission_denied"
    failed_event = next(event for event in list_events(conn, limit=20) if event["event_type"] == "tool.failed")
    assert json.loads(failed_event["metadata"])["policy_outcome"]["kind"] == "needs_operator"
    requests = list_test_command_allowlist_requests(conn, status="requested")
    assert len(requests) == 1
    assert requests[0]["command"] == ["npm", "start"]
    allowlist_event = next(
        event for event in list_events(conn, limit=20) if event["event_type"] == "test_command_allowlist.requested"
    )
    assert json.loads(allowlist_event["metadata"])["policy_outcome"] == {
        "kind": "needs_operator",
        "owner": "operator",
        "retryable": True,
        "reason": "worker requested a test_command that is not in the configured allowlist",
    }


@pytest.mark.parametrize("python_command", [["python", "-c", "print('nope')"], [sys.executable, "-c", "print('nope')"]])
def test_python_eval_test_command_is_permanently_denied_without_allowlist_request(conn, config, python_command):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": python_command}, "."),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 1
    assert result.error_class == "permission_denied"
    assert "arbitrary interpreter evaluation commands are forbidden" in result.stderr
    assert "allowlist_request_id=" not in result.stderr
    assert list_test_command_allowlist_requests(conn, status="requested") == []
    failed_event = next(event for event in list_events(conn, limit=20) if event["event_type"] == "tool.failed")
    assert json.loads(failed_event["metadata"])["policy_outcome"]["kind"] == "request_changes"
    assert json.loads(failed_event["metadata"])["policy_outcome"]["owner"] == "worker_team"


def test_python_eval_test_command_cannot_be_seeded_as_allowlist_request(conn, config):
    with pytest.raises(ValueError, match="arbitrary interpreter evaluation commands are forbidden"):
        ensure_test_command_allowlist_request(
            conn,
            config,
            command=["python", "-c", "print('nope')"],
            project_id=None,
            task_id=None,
            tool_request_id=None,
            requested_by="tester",
            reason="should never be approvable",
        )


def test_generic_utility_test_command_cannot_be_seeded_as_allowlist_request(conn, config):
    with pytest.raises(ValueError, match="exact recognized test, build, check, or program-start command"):
        ensure_test_command_allowlist_request(
            conn,
            config,
            command=["printf", "not a test command"],
            project_id=None,
            task_id=None,
            tool_request_id=None,
            requested_by="tester",
            reason="generic utility command should not be approvable",
        )


def test_existing_python_eval_allowlist_request_cannot_be_approved(conn, config):
    command = ["python", "-c", "print('nope')"]
    conn.execute(
        """
        INSERT INTO test_command_allowlist_requests
            (id, project_id, task_id, tool_request_id, command, command_key, status, reason, requested_by, requested_at, metadata)
        VALUES (?, NULL, NULL, NULL, ?, ?, 'requested', ?, 'tester', ?, ?)
        """,
        (
            "python-eval-request",
            json.dumps(command),
            command_key(command),
            "legacy request before permanent deny policy",
            now(),
            "{}",
        ),
    )

    with pytest.raises(ValueError, match="arbitrary interpreter evaluation commands are forbidden"):
        approve_test_command_allowlist_request(conn, config, "python-eval-request")


def test_json_validation_test_command_is_builtin_allowed(conn, config, monkeypatch):
    calls = []

    def fake_run_command(command, workdir, timeout):
        calls.append(command)
        return ToolExecutionResult(0, "ok", "", "command completed", None, 4)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run_command)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": [sys.executable, "-m", "json.tool", ".asec/sprint_planning_context.json"]},
            ".",
        ),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    assert calls == [[sys.executable, "-m", "json.tool", ".asec/sprint_planning_context.json"]]
    assert list_test_command_allowlist_requests(conn, status="requested") == []


def test_shell_eval_test_command_is_permanently_denied_without_allowlist_request(conn, config):
    command = [
        "bash",
        "-lc",
        "printf 'TOP_LEVEL_FILES\\n'; find . -maxdepth 2 -type f | sed 's#^./##' | sort | head -200; "
        "printf '\\nTEST_HINTS\\n'; find . -maxdepth 3 \\( -name 'pytest.ini' -o -name 'pyproject.toml' "
        "-o -name 'tox.ini' -o -name 'setup.cfg' -o -name 'conftest.py' -o -path './tests/*' \\) "
        "| sed 's#^./##' | sort | head -200",
    ]

    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": command}, "."),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 1
    assert result.error_class == "permission_denied"
    assert "arbitrary shell evaluation commands are forbidden" in result.stderr
    assert list_test_command_allowlist_requests(conn, status="requested") == []


def test_json_validation_rejects_parent_directory_path(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": [sys.executable, "-m", "json.tool", "../x.json"]}, "."),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.error_class == "permission_denied"
    assert "exact recognized test, build, check, or program-start command" in result.stderr
    assert list_test_command_allowlist_requests(conn, status="requested") == []


def test_approved_test_command_allowlist_request_allows_command(conn, config, monkeypatch):
    calls = []

    def fake_run_command(command, workdir, timeout):
        calls.append((command, workdir, timeout))
        return ToolExecutionResult(0, "ok", "", "command completed", None, 4)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run_command)
    project_id = create_project(conn, config, ProjectCreate("Repo Project", "Test allowlist approval", str(config.root)))
    task_id = _ready_task_for_project(conn, config, project_id, "Allowed command task")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": ["npm", "start"]}, ".", task_id=task_id),
    )
    denied = run_tool_request(conn, config, request_id)
    allowlist_request_id = list_test_command_allowlist_requests(conn, status="requested")[0]["id"]
    approve_test_command_allowlist_request(conn, config, allowlist_request_id)

    allowed = run_tool_request(conn, config, request_id)

    assert denied.error_class == "permission_denied"
    assert allowed.exit_code == 0
    assert calls[0][0] == ["npm", "start"]
    approved_event = next(event for event in list_events(conn, limit=20) if event["event_type"] == "test_command_allowlist.approved")
    assert json.loads(approved_event["metadata"])["policy_outcome"]["kind"] == "accept"


def test_approved_test_command_allowlist_request_is_repo_scoped(conn, config, monkeypatch):
    calls = []

    def fake_run_command(command, workdir, timeout):
        calls.append(command)
        return ToolExecutionResult(0, "ok", "", "command completed", None, 4)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run_command)
    project_id = create_project(conn, config, ProjectCreate("Repo Project", "Test allowlist scope", str(config.root)))
    first_task_id = _ready_task_for_project(conn, config, project_id, "First task")
    second_task_id = _ready_task_for_project(conn, config, project_id, "Second task")
    (config.root / "other").mkdir()
    other_project_id = create_project(conn, config, ProjectCreate("Other Repo", "Test allowlist isolation", str(config.root / "other")))
    other_task_id = _ready_task_for_project(conn, config, other_project_id, "Other task")
    first_request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": ["npm", "start"]}, ".", task_id=first_task_id),
    )
    same_repo_request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": ["npm", "start"]}, ".", task_id=second_task_id),
    )
    other_repo_request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": ["npm", "start"]}, ".", task_id=other_task_id),
    )

    denied = run_tool_request(conn, config, first_request_id)
    approve_test_command_allowlist_request(conn, config, list_test_command_allowlist_requests(conn, status="requested")[0]["id"])
    same_repo = run_tool_request(conn, config, same_repo_request_id)
    other_repo = run_tool_request(conn, config, other_repo_request_id)

    assert denied.error_class == "permission_denied"
    assert same_repo.exit_code == 0
    assert other_repo.error_class == "permission_denied"
    assert calls == [["npm", "start"]]


def test_execute_tool_async_uses_test_command_allowlist(conn, config, monkeypatch):
    async def fake_run_command_async(command_arg, workdir, timeout):
        return ToolExecutionResult(0, "allowed-async\n", "", "command completed", None, 4)

    monkeypatch.setattr(test_command_adapter, "run_command_async", fake_run_command_async)
    project_id = create_project(conn, config, ProjectCreate("Repo Project", "Async tool execution", str(config.root)))
    task_id = _ready_task_for_project(conn, config, project_id, "Async command task")
    command = ["npm", "test"]
    allowlist_request_id = ensure_test_command_allowlist_request(
        conn,
        config,
        command=command,
        project_id=project_id,
        task_id=None,
        tool_request_id=None,
        requested_by="tester",
        reason="async command execution test",
    )
    approve_test_command_allowlist_request(conn, config, allowlist_request_id)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": command, "timeout_seconds": 10},
            ".",
            task_id=task_id,
            project_id=project_id,
        ),
    )
    row = conn.execute("SELECT * FROM tool_requests WHERE id = ?", (request_id,)).fetchone()

    result = asyncio.run(execute_tool_async(conn, config, row, json.loads(row["arguments"]), timeout=30))

    assert result.exit_code == 0
    assert result.stdout.strip() == "allowed-async"


def test_run_tool_request_async_persists_command_result_and_trace(conn, config, monkeypatch):
    async def fake_run_command_async(command_arg, workdir, timeout):
        return ToolExecutionResult(0, "persisted-async\n", "", "command completed", None, 4)

    monkeypatch.setattr(test_command_adapter, "run_command_async", fake_run_command_async)
    project_id = create_project(conn, config, ProjectCreate("Repo Project", "Async persisted command", str(config.root)))
    task_id = _ready_task_for_project(conn, config, project_id, "Async persisted command task")
    command = ["npm", "test"]
    allowlist_request_id = ensure_test_command_allowlist_request(
        conn,
        config,
        command=command,
        project_id=project_id,
        task_id=None,
        tool_request_id=None,
        requested_by="tester",
        reason="async persisted tool lifecycle test",
    )
    approve_test_command_allowlist_request(conn, config, allowlist_request_id)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": command, "timeout_seconds": 10},
            ".",
            task_id=task_id,
            project_id=project_id,
        ),
    )

    result = asyncio.run(run_tool_request_async(conn, config, request_id, timeout=30))

    assert result.exit_code == 0
    assert result.stdout.strip() == "persisted-async"
    row = conn.execute("SELECT * FROM tool_results WHERE tool_request_id = ?", (request_id,)).fetchone()
    assert row["error_class"] == "none"
    request = conn.execute("SELECT * FROM tool_requests WHERE id = ?", (request_id,)).fetchone()
    assert request["status"] == "succeeded"
    traces = list_trace_events(conn, tool_execution_id=request_id)
    tool_traces = [trace for trace in traces if trace["event_type"].startswith("tool.execution.")]
    lock_traces = [trace for trace in traces if trace["event_type"].startswith("lock.")]
    assert [trace["event_type"] for trace in tool_traces] == ["tool.execution.started", "tool.execution.finished"]
    assert [trace["metadata"]["execution_mode"] for trace in tool_traces] == ["async", "async"]
    assert [trace["event_type"] for trace in lock_traces] == ["lock.acquired", "lock.released"]


def test_run_tool_request_async_persists_timeout_result_and_trace(conn, config, monkeypatch):
    async def fake_run_command_async(command_arg, workdir, timeout):
        return ToolExecutionResult(1, "", "timed out", "command timed out", "timeout", 1)

    monkeypatch.setattr(test_command_adapter, "run_command_async", fake_run_command_async)
    project_id = create_project(conn, config, ProjectCreate("Repo Project", "Async timeout command", str(config.root)))
    task_id = _ready_task_for_project(conn, config, project_id, "Async timeout command task")
    command = ["npm", "test"]
    allowlist_request_id = ensure_test_command_allowlist_request(
        conn,
        config,
        command=command,
        project_id=project_id,
        task_id=None,
        tool_request_id=None,
        requested_by="tester",
        reason="async timeout tool lifecycle test",
    )
    approve_test_command_allowlist_request(conn, config, allowlist_request_id)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": command},
            ".",
            task_id=task_id,
            project_id=project_id,
        ),
    )

    result = asyncio.run(run_tool_request_async(conn, config, request_id, timeout=0))

    assert result.exit_code == 1
    assert result.error_class == "timeout"
    row = conn.execute("SELECT * FROM tool_results WHERE tool_request_id = ?", (request_id,)).fetchone()
    assert row["error_class"] == "timeout"
    request = conn.execute("SELECT * FROM tool_requests WHERE id = ?", (request_id,)).fetchone()
    assert request["status"] == "failed"
    tool_traces = [
        trace for trace in list_trace_events(conn, tool_execution_id=request_id) if trace["event_type"].startswith("tool.execution.")
    ]
    assert [trace["event_type"] for trace in tool_traces] == ["tool.execution.started", "tool.execution.failed"]
    assert tool_traces[1]["metadata"]["error_class"] == "timeout"
    assert tool_traces[1]["metadata"]["execution_mode"] == "async"


def test_open_test_command_allowlist_query_uses_explicit_null_clauses():
    class FakeCursor:
        def fetchone(self):
            return None

    class FakeConnection:
        def __init__(self):
            self.calls = []

        def execute(self, query, params):
            self.calls.append((query, params))
            return FakeCursor()

    conn = FakeConnection()

    get_open_test_command_allowlist_request(
        conn,
        command_key='["npm","test"]',
        project_id=None,
        task_id="task-1",
    )

    query, params = conn.calls[0]
    assert "project_id IS NULL" in query
    assert "task_id = ?" not in query
    assert "IS NULL) OR" not in query
    assert params == ('["npm","test"]',)


def test_read_file_under_root_succeeds(conn, config):
    (config.root / "README.md").write_text("hello", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "read_file", {"path": "README.md"}, "."),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.stdout == "hello"


def test_read_file_supports_inclusive_line_range(conn, config):
    (config.root / "README.md").write_text("one\ntwo\nthree\nfour\n", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "read_file",
            {"path": "README.md", "start_line": 2, "end_line": 3},
            ".",
        ),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    assert result.stdout == "two\nthree\n"
    assert result.summary == "read README.md lines 2-3"


def test_read_file_supports_open_ended_line_range(conn, config):
    (config.root / "README.md").write_text("one\ntwo\nthree\n", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "read_file", {"path": "README.md", "start_line": 2}, "."),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.stdout == "two\nthree\n"


def test_list_files_skips_runtime_and_vendor_directories(conn, config):
    (config.root / "src").mkdir()
    (config.root / "src" / "app.py").write_text("print('ok')\n", encoding="utf-8")
    (config.root / ".asec" / "artifacts").mkdir(parents=True, exist_ok=True)
    (config.root / ".asec" / "artifacts" / "large.json").write_text("{}", encoding="utf-8")
    (config.root / ".venv" / "lib").mkdir(parents=True)
    (config.root / ".venv" / "lib" / "site.py").write_text("", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "list_files", {"path": "."}, "."),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    listed = result.stdout.splitlines()
    assert "src/app.py" in listed
    assert ".asec/artifacts/large.json" not in listed
    assert ".venv/lib/site.py" not in listed


def test_list_files_truncates_large_outputs(conn, config, monkeypatch):
    import asec.tools.adapters.list_files as list_files_adapter

    monkeypatch.setattr(list_files_adapter, "DEFAULT_LIST_LIMIT", 2)
    (config.root / "src").mkdir()
    for name in ["a.py", "b.py", "c.py"]:
        (config.root / "src" / name).write_text("", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "list_files", {"path": "src"}, "."),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    assert result.stdout.splitlines() == [
        "src/a.py",
        "src/b.py",
        "[truncated: showing 2 of 3 files]",
    ]
    assert result.summary == "listed 2 of 3 files"


def test_code_intelligence_query_reads_task_context_bundle(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Context Project", "Test context queries", str(config.root)))
    (config.root / "src").mkdir()
    (config.root / "src" / "app.py").write_text("def run():\n    return 'ok'\n", encoding="utf-8")
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Inspect context",
            goal="Use code intelligence",
            owner_role="engineer",
            owned_paths=["src"],
            acceptance_criteria=["context can be queried"],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "code_intelligence_query",
            {"kind": "selected_paths", "path": "src", "limit": 10},
            ".",
            task_id=task_id,
        ),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    payload = json.loads(result.stdout)
    assert payload["kind"] == "selected_paths"
    assert "src/app.py" in payload["items"]
    traces = list_trace_events(conn, tool_execution_id=request_id, event_type="code_intelligence.query.executed")
    assert len(traces) == 1
    assert traces[0]["source"] == "code_intelligence.query_tool"
    assert traces[0]["target_id"] == request_id
    assert traces[0]["metadata"]["kind"] == "selected_paths"
    assert traces[0]["metadata"]["path_filter"] == "src"
    assert traces[0]["metadata"]["result_count"] == 1


def test_read_file_outside_root_fails(conn, config):
    outside = config.root.parent / "outside.txt"
    outside.write_text("secret", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "read_file", {"path": str(outside)}, "."),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 1
    assert "outside project root" in result.stderr


def test_destructive_request_is_denied(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": ["rm", "-rf", "."]}, "."),
    )
    row = conn.execute("SELECT status, permission_class FROM tool_requests WHERE id = ?", (request_id,)).fetchone()
    assert row["status"] == "denied"
    assert row["permission_class"] == "destructive"
    event = next(event for event in list_events(conn, limit=5) if event["event_type"] == "tool.denied")
    assert event["target_id"] == request_id
    metadata = json.loads(event["metadata"])
    assert metadata["permission"] == "destructive"
    assert metadata["reason"] == "destructive actions are denied by default"
    assert metadata["policy_outcome"] == {
        "kind": "request_changes",
        "owner": "worker_team",
        "retryable": True,
        "reason": "destructive actions are denied by default",
    }
    traces = [
        trace
        for trace in list_trace_events(conn, event_type="permission.decision.recorded")
        if trace["target_id"] == request_id
    ]
    assert len(traces) == 1
    assert traces[0]["source"] == "permission.tool_classifier"
    assert traces[0]["status"] == "denied"
    assert traces[0]["metadata"]["permission_class"] == "destructive"
    assert traces[0]["metadata"]["denied"] is True
    assert traces[0]["metadata"]["approval_required"] is False


def test_denied_request_cannot_be_approved_or_run(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": ["rm", "-rf", "."]}, "."),
    )

    with pytest.raises(ValueError, match="denied tool request cannot be approved"):
        approve_tool_request(conn, config, request_id)
    with pytest.raises(ValueError, match="tool request is denied"):
        run_tool_request(conn, config, request_id)

    assert list_approvals(conn, target_type="tool_request", target_id=request_id) == []
    assert conn.execute("SELECT * FROM tool_results WHERE tool_request_id = ?", (request_id,)).fetchone() is None


@pytest.mark.parametrize(
    ("command", "permission_class"),
    [
        (["pip", "install", "requests"], "dependency_install"),
        (["curl", "https://example.com"], "network_access"),
        (["print", "secret-token"], "credential_access"),
        (["git", "checkout", "-b", "feature/tool-executor"], "git_branching"),
        (["git", "merge", "feature/tool-executor"], "git_merge"),
        (["npm", "run", "deploy"], "deployment"),
    ],
)
def test_approval_required_request_cannot_run_before_approval(conn, config, command, permission_class):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": command}, "."),
    )
    row = conn.execute(
        "SELECT status, approval_status, permission_class FROM tool_requests WHERE id = ?",
        (request_id,),
    ).fetchone()
    assert row["status"] == "waiting_for_approval"
    assert row["approval_status"] == "required"
    assert row["permission_class"] == permission_class

    with pytest.raises(ValueError, match="requires approval before execution"):
        run_tool_request(conn, config, request_id)

    assert conn.execute("SELECT * FROM tool_results WHERE tool_request_id = ?", (request_id,)).fetchone() is None


@pytest.mark.parametrize(
    ("tool_name", "arguments", "message"),
    [
        ("read_file", {}, "missing required"),
        ("read_file", {"path": ""}, "non-empty string"),
        ("read_file", {"path": "README.md", "start_line": 0}, "positive integer"),
        ("read_file", {"path": "README.md", "end_line": True}, "positive integer"),
        ("read_file", {"path": "README.md", "start_line": 3, "end_line": 2}, "less than or equal"),
        ("list_files", {"path": "." , "recursive": True}, "unsupported argument"),
        ("git_status", {"porcelain": True}, "unsupported argument"),
        ("test_command", {"command": "pytest"}, "non-empty list"),
        ("test_command", {"command": ["python", ""]}, "non-empty strings"),
        ("write_file", {"path": "src/example.txt"}, "missing required"),
        ("write_file", {"path": "src/example.txt", "content": 1}, "content must be a string"),
        ("edit_file", {"path": "src/example.txt", "old": "", "new": "beta"}, "non-empty string"),
        ("edit_file", {"path": "src/example.txt", "old": "alpha", "new": 1}, "new must be a string"),
    ],
)
def test_tool_request_rejects_malformed_arguments_before_persistence(conn, config, tool_name, arguments, message):
    with pytest.raises(ValueError, match=message):
        create_tool_request(
            conn,
            config,
            ToolRequestCreate("tester", tool_name, arguments, "."),
        )
    assert conn.execute("SELECT COUNT(*) AS count FROM tool_requests").fetchone()["count"] == 0


def test_test_command_logs_output(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": ["python", "-m", "pytest", "--version"]},
            ".",
        ),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 0
    assert "pytest" in result.stdout
    row = conn.execute("SELECT * FROM tool_results WHERE tool_request_id = ?", (request_id,)).fetchone()
    assert row["error_class"] == "none"
    assert row["stdout_ref"]
    assert row["stderr_ref"]
    assert row["duration_ms"] >= 0


def test_tool_request_trace_joins_request_result_approvals_and_events(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "dry_run", {"x": 1}, ".", project_id="project-1"),
        actor="agent",
    )
    approve_tool_request(conn, config, request_id, actor="lead")
    run_tool_request(conn, config, request_id)

    trace = get_tool_request_trace(conn, request_id)

    assert trace["request"]["id"] == request_id
    assert trace["request"]["arguments"] == {"x": 1}
    assert trace["request"]["project_id"] == "project-1"
    assert trace["result"]["exit_code"] == 0
    assert trace["result"]["error_class"] == "none"
    assert trace["approvals"][0]["actor"] == "lead"
    assert trace["approvals"][0]["metadata"]["tool_name"] == "dry_run"
    assert [event["event_type"] for event in trace["events"]] == [
        "tool.requested",
        "tool.approved",
        "tool.executed",
    ]


def test_tool_request_summaries_filter_by_project_and_task(conn, config):
    task_id = _ready_write_task(conn, config)
    project_id = conn.execute("SELECT project_id FROM tasks WHERE id = ?", (task_id,)).fetchone()["project_id"]
    first_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "write_file",
            {"path": "src/example.txt", "content": "hello"},
            ".",
            task_id=task_id,
        ),
    )
    second_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "dry_run", {"x": 1}, ".", project_id="project-2"),
    )
    run_tool_request(conn, config, first_id)

    assert [row["id"] for row in list_tool_request_summaries(conn, project_id=project_id)] == [first_id]
    assert [row["id"] for row in list_tool_request_summaries(conn, task_id=task_id)] == [first_id]
    all_rows = list_tool_request_summaries(conn)

    assert [row["id"] for row in all_rows] == [first_id, second_id]
    assert all_rows[0]["result"]["error_class"] == "none"
    assert all_rows[1]["result"] is None


def test_task_scoped_tool_request_rejects_mismatched_project(conn, config):
    task_id = _ready_write_task(conn, config)

    with pytest.raises(ValueError, match="project_id must match task project_id"):
        create_tool_request(
            conn,
            config,
            ToolRequestCreate(
                "tester",
                "write_file",
                {"path": "src/example.txt", "content": "hello"},
                ".",
                project_id="wrong-project",
                task_id=task_id,
            ),
        )


def test_test_command_nonzero_result_uses_command_failed_error_class(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": ["python", "-m", "pytest", "--bad-option"]},
            ".",
        ),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code != 0
    assert result.error_class == "command_failed"
    row = conn.execute("SELECT * FROM tool_results WHERE tool_request_id = ?", (request_id,)).fetchone()
    assert row["error_class"] == "command_failed"


def test_test_command_timeout_result_uses_timeout_error_class(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": ["python", "-m", "pytest", "--version"]},
            ".",
        ),
    )
    result = run_tool_request(conn, config, request_id, timeout=0)
    assert result.exit_code == 1
    assert result.error_class == "timeout"
    row = conn.execute("SELECT * FROM tool_results WHERE tool_request_id = ?", (request_id,)).fetchone()
    assert row["error_class"] == "timeout"
    traces = list_trace_events(conn, tool_execution_id=request_id)
    tool_traces = [trace for trace in traces if trace["event_type"].startswith("tool.execution.")]
    lock_traces = [trace for trace in traces if trace["event_type"].startswith("lock.")]
    assert [trace["event_type"] for trace in tool_traces] == ["tool.execution.started", "tool.execution.failed"]
    assert [trace["event_type"] for trace in lock_traces] == ["lock.acquired", "lock.released"]
    assert tool_traces[1]["metadata"]["exit_code"] == 1
    assert tool_traces[1]["metadata"]["error_class"] == "timeout"
    assert {trace["metadata"]["lock_key"] for trace in lock_traces} == {"workspace:."}


def test_test_command_uses_request_timeout_seconds(conn, config, monkeypatch):
    calls = []

    def fake_run_command(command, cwd, timeout):
        calls.append((command, cwd, timeout))
        return ToolExecutionResult(0, "ok", "", "command completed", None, 1)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run_command)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": ["python", "-m", "pytest", "--version"], "timeout_seconds": 120},
            ".",
        ),
    )

    result = run_tool_request(conn, config, request_id, timeout=30)

    assert result.exit_code == 0
    assert calls[0][2] == 120


def test_full_pytest_command_without_request_timeout_runs_without_timeout(conn, config, monkeypatch):
    calls = []

    def fake_run_command(command, cwd, timeout):
        calls.append((command, cwd, timeout))
        return ToolExecutionResult(0, "ok", "", "command completed", None, 1)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run_command)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": ["python", "-m", "pytest"]}, "."),
    )

    result = run_tool_request(conn, config, request_id, timeout=30)

    assert result.exit_code == 0
    assert calls[0][2] is None


def test_targeted_pytest_command_without_request_timeout_uses_default_timeout(conn, config, monkeypatch):
    calls = []

    def fake_run_command(command, cwd, timeout):
        calls.append((command, cwd, timeout))
        return ToolExecutionResult(0, "ok", "", "command completed", None, 1)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run_command)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": ["python", "-m", "pytest", "tests/test_tool_executor.py"]},
            ".",
        ),
    )

    result = run_tool_request(conn, config, request_id, timeout=30)

    assert result.exit_code == 0
    assert calls[0][2] == 30


def test_test_command_acquires_and_releases_workspace_lock(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": ["python", "-m", "pytest", "--version"]},
            ".",
        ),
    )
    row = conn.execute("SELECT lock_keys FROM tool_requests WHERE id = ?", (request_id,)).fetchone()
    assert json.loads(row["lock_keys"]) == ["workspace:."]
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 0
    assert list_locks(conn) == []


def test_test_command_waits_when_workspace_lock_is_held(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": ["python", "-m", "pytest", "--version"]},
            ".",
        ),
    )
    assert acquire_lock(conn, "workspace:.", "other-worker")
    with pytest.raises(ValueError, match="waiting for lock"):
        run_tool_request(conn, config, request_id)
    row = conn.execute("SELECT status FROM tool_requests WHERE id = ?", (request_id,)).fetchone()
    assert row["status"] == "waiting_for_lock"
    event = next(event for event in list_events(conn, limit=5) if event["event_type"] == "tool.waiting_for_lock")
    assert event["target_id"] == request_id
    metadata = json.loads(event["metadata"])
    assert metadata["tool_name"] == "test_command"
    assert metadata["lock_keys"] == ["workspace:."]
    assert metadata["owner"] == f"tool_request:{request_id}"


def test_tool_approval_creates_approval_record(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "dry_run", {"x": 1}, "."),
    )
    approve_tool_request(conn, config, request_id)
    approvals = list_approvals(conn, target_type="tool_request", target_id=request_id)
    assert len(approvals) == 1
    assert approvals[0]["decision"] == "approved"
    assert approvals[0]["actor"] == "operator"
    assert json.loads(approvals[0]["metadata"])["tool_name"] == "dry_run"


def _write_task(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Write Project", "Test writes", str(config.root)))
    return create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Write file",
            goal="Write an owned file",
            owner_role="engineer",
            owned_paths=["src"],
            acceptance_criteria=["file is written"],
        ),
    )


def _ready_task_for_project(conn, config, project_id, title):
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title=title,
            goal="Run a repo-scoped command",
            owner_role="engineer",
            owned_paths=["src"],
            acceptance_criteria=["command policy is enforced"],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    return task_id


def _ready_write_task(conn, config):
    task_id = _write_task(conn, config)
    task = conn.execute("SELECT project_id FROM tasks WHERE id = ?", (task_id,)).fetchone()
    map_id = list_codebase_maps(conn, project_id=task["project_id"])[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    return task_id


def test_task_scoped_write_requires_ready_or_running_task(conn, config):
    task_id = _write_task(conn, config)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "write_file", {"path": "src/example.txt", "content": "hello"}, ".", task_id=task_id),
    )

    with pytest.raises(ValueError, match="task status ready or running"):
        run_tool_request(conn, config, request_id)

    assert conn.execute("SELECT * FROM tool_results WHERE tool_request_id = ?", (request_id,)).fetchone() is None
    assert not (config.root / "src/example.txt").exists()


def test_target_repo_write_marks_code_map_stale_without_artifact_path_leak(conn, config):
    target_repo = config.root / "target_repo"
    (target_repo / "src").mkdir(parents=True)
    (target_repo / "src" / "example.py").write_text("VALUE = 1\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("External Project", "Desc", str(target_repo)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Write external repo file",
            goal="Update target repo file",
            owner_role="engineer",
            owned_paths=["src"],
            acceptance_criteria=["file is updated"],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    workspace_config = config.with_root(target_repo)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "write_file",
            {"path": "src/example.py", "content": "VALUE = 2\n"},
            ".",
            project_id=project_id,
            task_id=task_id,
        ),
        workspace_config=workspace_config,
    )

    result = run_tool_request(conn, config, request_id, workspace_config=workspace_config)

    assert result.exit_code == 0
    assert (target_repo / "src" / "example.py").read_text(encoding="utf-8") == "VALUE = 2\n"
    assert get_codebase_map(conn, map_id)["status"] == "stale"
    events = list_events(conn, limit=20)
    assert any(event["event_type"] == "codebase_map.stale" for event in events)


def test_task_scoped_write_requires_current_capability_readiness(conn, config):
    task_id = _ready_write_task(conn, config)
    conn.execute("UPDATE tasks SET required_capabilities = ? WHERE id = ?", (json.dumps(["pytest"]), task_id))
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "write_file", {"path": "src/example.txt", "content": "hello"}, ".", task_id=task_id),
    )

    with pytest.raises(ValueError, match="available capabilities or explicit waiver: pytest"):
        run_tool_request(conn, config, request_id)

    assert conn.execute("SELECT * FROM tool_results WHERE tool_request_id = ?", (request_id,)).fetchone() is None
    assert not (config.root / "src/example.txt").exists()


def test_task_scoped_write_allows_needs_review_when_active_subloop_exists(conn, config):
    task_id = _ready_write_task(conn, config)
    create_worker_subloop(conn, config, task_id=task_id)
    conn.execute("UPDATE tasks SET status = 'needs_review' WHERE id = ?", (task_id,))
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "write_file", {"path": "src/example.txt", "content": "hello"}, ".", task_id=task_id),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    assert (config.root / "src/example.txt").read_text(encoding="utf-8") == "hello"


def test_write_file_inside_owned_path_succeeds(conn, config):
    task_id = _ready_write_task(conn, config)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "write_file", {"path": "src/example.txt", "content": "hello"}, ".", task_id=task_id),
    )
    row = conn.execute("SELECT lock_keys, permission_class FROM tool_requests WHERE id = ?", (request_id,)).fetchone()
    assert row["permission_class"] == "workspace_write"
    assert json.loads(row["lock_keys"]) == ["path:src/example.txt"]
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 0
    assert (config.root / "src/example.txt").read_text(encoding="utf-8") == "hello"
    assert list_locks(conn) == []


def test_successful_write_file_marks_codebase_map_stale(conn, config):
    task_id = _ready_write_task(conn, config)
    project_id = conn.execute("SELECT project_id FROM tasks WHERE id = ?", (task_id,)).fetchone()["project_id"]
    (config.root / "src").mkdir()
    (config.root / "src/example.txt").write_text("old", encoding="utf-8")
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "write_file", {"path": "src/example.txt", "content": "new"}, ".", task_id=task_id),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    assert get_codebase_map(conn, map_id)["status"] == "stale"
    assert list_code_files(conn, codebase_map_id=map_id)[0]["scan_status"] == "stale"
    event = next(event for event in list_events(conn, limit=10) if event["event_type"] == "codebase_map.stale")
    metadata = json.loads(event["metadata"])
    assert event["target_id"] == map_id
    assert metadata["path"] == "src/example.txt"
    assert metadata["file_known"] is True


def test_failed_write_file_does_not_mark_codebase_map_stale(conn, config):
    task_id = _ready_write_task(conn, config)
    project_id = conn.execute("SELECT project_id FROM tasks WHERE id = ?", (task_id,)).fetchone()["project_id"]
    (config.root / "src").mkdir()
    (config.root / "src/example.txt").write_text("old", encoding="utf-8")
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "write_file", {"path": "docs/example.txt", "content": "new"}, ".", task_id=task_id),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 1
    assert get_codebase_map(conn, map_id)["status"] == "ready"
    assert list_code_files(conn, codebase_map_id=map_id)[0]["scan_status"] == "unsupported"
    assert "codebase_map.stale" not in [event["event_type"] for event in list_events(conn, limit=10)]


def test_write_file_requires_task_id(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "write_file", {"path": "src/example.txt", "content": "hello"}, "."),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 1
    assert "requires task_id" in result.stderr
    event = next(event for event in list_events(conn, limit=10) if event["event_type"] == "tool.failed")
    assert event["target_id"] == request_id
    metadata = json.loads(event["metadata"])
    assert metadata["tool_name"] == "write_file"
    assert metadata["exit_code"] == 1
    assert metadata["error_class"] == "validation_error"
    assert metadata["summary"] == "tool execution failed"
    assert metadata["stdout_ref"]
    assert metadata["stderr_ref"]


def test_write_file_outside_owned_path_fails(conn, config):
    task_id = _ready_write_task(conn, config)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "write_file", {"path": "docs/example.txt", "content": "hello"}, ".", task_id=task_id),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 1
    assert result.error_class == "ownership_violation"
    assert "owned_paths" in result.stderr
    assert not (config.root / "docs/example.txt").exists()


def test_write_file_outside_root_is_rejected(conn, config):
    task_id = _write_task(conn, config)
    with pytest.raises(ValueError, match="outside project root"):
        create_tool_request(
            conn,
            config,
            ToolRequestCreate(
                "tester",
                "write_file",
                {"path": str(config.root.parent / "outside.txt"), "content": "hello"},
                ".",
                task_id=task_id,
            ),
        )


def test_edit_file_single_replacement_inside_owned_path_succeeds(conn, config):
    task_id = _ready_write_task(conn, config)
    path = config.root / "src/example.txt"
    path.parent.mkdir()
    path.write_text("alpha\nbeta\n", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "edit_file",
            {"path": "src/example.txt", "old": "beta", "new": "gamma"},
            ".",
            task_id=task_id,
        ),
    )
    row = conn.execute("SELECT lock_keys, permission_class FROM tool_requests WHERE id = ?", (request_id,)).fetchone()
    assert row["permission_class"] == "workspace_write"
    assert json.loads(row["lock_keys"]) == ["path:src/example.txt"]
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 0
    assert path.read_text(encoding="utf-8") == "alpha\ngamma\n"


def test_successful_edit_file_marks_codebase_map_stale(conn, config):
    task_id = _ready_write_task(conn, config)
    project_id = conn.execute("SELECT project_id FROM tasks WHERE id = ?", (task_id,)).fetchone()["project_id"]
    path = config.root / "src/example.txt"
    path.parent.mkdir()
    path.write_text("alpha\nbeta\n", encoding="utf-8")
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "edit_file",
            {"path": "src/example.txt", "old": "beta", "new": "gamma"},
            ".",
            task_id=task_id,
        ),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    assert get_codebase_map(conn, map_id)["status"] == "stale"
    assert list_code_files(conn, codebase_map_id=map_id)[0]["scan_status"] == "stale"


def test_edit_file_requires_task_id(conn, config):
    (config.root / "src").mkdir()
    (config.root / "src/example.txt").write_text("alpha", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "edit_file", {"path": "src/example.txt", "old": "alpha", "new": "beta"}, "."),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 1
    assert "requires task_id" in result.stderr


def test_edit_file_outside_owned_path_fails(conn, config):
    task_id = _ready_write_task(conn, config)
    (config.root / "docs").mkdir()
    (config.root / "docs/example.txt").write_text("alpha", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "edit_file",
            {"path": "docs/example.txt", "old": "alpha", "new": "beta"},
            ".",
            task_id=task_id,
        ),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 1
    assert "owned_paths" in result.stderr
    assert (config.root / "docs/example.txt").read_text(encoding="utf-8") == "alpha"


def test_edit_file_requires_exactly_one_match(conn, config):
    task_id = _ready_write_task(conn, config)
    path = config.root / "src/example.txt"
    path.parent.mkdir()
    path.write_text("alpha\nalpha\n", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "edit_file",
            {"path": "src/example.txt", "old": "alpha", "new": "beta"},
            ".",
            task_id=task_id,
        ),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 1
    assert "exactly once" in result.stderr
    assert path.read_text(encoding="utf-8") == "alpha\nalpha\n"


def test_edit_file_rejects_missing_old_text(conn, config):
    task_id = _ready_write_task(conn, config)
    path = config.root / "src/example.txt"
    path.parent.mkdir()
    path.write_text("alpha\n", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "edit_file",
            {"path": "src/example.txt", "old": "beta", "new": "gamma"},
            ".",
            task_id=task_id,
        ),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 1
    assert "not found" in result.stderr
    assert path.read_text(encoding="utf-8") == "alpha\n"
