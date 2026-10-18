import asyncio
import json
import sys

import pytest

import asec.tools.adapters.test_command as test_command_adapter
from asec.monitoring.artifacts import now
from asec.monitoring.audit import list_events
from asec.control.models import ProjectCreate
from asec.tools.models import ToolRequestCreate
from asec.control.projects import create_project
from asec.tools.executor import (
    create_tool_request,
    get_tool_request_trace,
    run_tool_request as _run_tool_request,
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
from asec.tools.allowlist import test_command_policy_denial_reason as command_policy_denial_reason


def test_test_command_rejects_tool_output_label_as_executable():
    assert command_policy_denial_reason(["stderr=test_command", "is", "not", "allowed"]) == (
        "test_command must start with an executable name, not a tool-output label"
    )
from asec.tools.adapters.command_runner import run_command
from asec.tools.execution import execute_tool
from asec.tools.storage.repositories.allowlist import get_open_test_command_allowlist_request
from asec.tracing import list_trace_events
from tests.tools.test_tool_executor import _ready_task_for_project, run_tool_request


def test_node_test_command_with_repository_prefix_is_allowlistable():
    command = ["npm", "--prefix", "frontend", "test", "--", "--watchAll=false", "src/App.test.js"]

    assert command_policy_denial_reason(command) is None


def test_direct_node_test_command_is_allowlistable():
    command = ["node", "--test", "tests/mobile/agenda.test.js", "tests/team-a/store.test.js"]

    assert command_policy_denial_reason(command) is None


def test_missing_non_broad_command_is_operator_reviewable():
    command = ["python", "-m", "billing_platform.validation"]

    assert command_policy_denial_reason(command) is None


def test_package_gate_command_is_allowlistable_policy_blocker(conn, config, monkeypatch):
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

    assert result.error_class == "permission_denied"
    assert "test_command is not in the configured allowlist" in result.stderr
    assert calls == []
    requests = list_test_command_allowlist_requests(conn, status="requested")
    assert len(requests) == 1
    assert requests[0]["command"] == ["npm", "run", "gate:platform"]


def test_missing_non_broad_command_creates_operator_allowlist_request(conn, config, monkeypatch):
    calls: list[tuple[list[str], object]] = []

    def fake_run(command, workdir, timeout, env=None):
        calls.append((command, workdir))
        return ToolExecutionResult(0, "ok", "", "command completed", None, 1)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run)
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "test_command", {"command": ["python", "-m", "billing_platform.validation"]}, "."),
    )

    result = run_tool_request(conn, config, request_id)

    assert result.error_class == "permission_denied"
    assert "test_command is not in the configured allowlist" in result.stderr
    assert "allowlist_request_id=" in result.stderr
    assert calls == []
    requests = list_test_command_allowlist_requests(conn, status="requested")
    assert len(requests) == 1
    assert requests[0]["command"] == ["python", "-m", "billing_platform.validation"]


def test_node_test_command_with_parent_prefix_remains_denied():
    command = ["npm", "--prefix", "../other-repo", "test"]

    assert "parent-directory or absolute path" in (command_policy_denial_reason(command) or "")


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

    async def fake_run_command(command, workdir, timeout):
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
        run_command([sys.executable, "-c", "print('async-ok')"], cwd=tmp_path, timeout=10)
    )

    assert result.exit_code == 0
    assert result.stdout.strip() == "async-ok"
    assert result.error_class == "none"


def test_async_command_runner_reports_timeout(tmp_path):
    result = asyncio.run(
        run_command([sys.executable, "-c", "import time; time.sleep(1)"], cwd=tmp_path, timeout=1)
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
    with pytest.raises(ValueError, match="generic utility commands are too broad"):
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

    async def fake_run_command(command, workdir, timeout):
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
    assert "parent-directory or absolute path" in result.stderr
    assert list_test_command_allowlist_requests(conn, status="requested") == []


def test_shell_control_fragments_are_permanently_denied(conn, config):
    with pytest.raises(ValueError, match="shell control syntax"):
        ensure_test_command_allowlist_request(
            conn,
            config,
            command=["npm", "test", "&&", "npm", "run", "build"],
            project_id=None,
            task_id=None,
            tool_request_id=None,
            requested_by="tester",
            reason="shell chaining should not be approvable",
        )


def test_approved_test_command_allowlist_request_allows_command(conn, config, monkeypatch):
    calls = []

    async def fake_run_command(command, workdir, timeout):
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

    async def fake_run_command(command, workdir, timeout):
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


def test_execute_tool_uses_test_command_allowlist(conn, config, monkeypatch):
    async def fake_run_command(command_arg, workdir, timeout):
        return ToolExecutionResult(0, "allowed-async\n", "", "command completed", None, 4)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run_command)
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

    result = asyncio.run(execute_tool(conn, config, row, json.loads(row["arguments"]), timeout=30))

    assert result.exit_code == 0
    assert result.stdout.strip() == "allowed-async"


def test_run_tool_request_persists_command_result_and_trace(conn, config, monkeypatch):
    async def fake_run_command(command_arg, workdir, timeout):
        return ToolExecutionResult(0, "persisted-async\n", "", "command completed", None, 4)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run_command)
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

    result = asyncio.run(_run_tool_request(conn, config, request_id, timeout=30))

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


def test_run_tool_request_persists_timeout_result_and_trace(conn, config, monkeypatch):
    async def fake_run_command(command_arg, workdir, timeout):
        return ToolExecutionResult(1, "", "timed out", "command timed out", "timeout", 1)

    monkeypatch.setattr(test_command_adapter, "run_command", fake_run_command)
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

    result = asyncio.run(_run_tool_request(conn, config, request_id, timeout=0))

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
