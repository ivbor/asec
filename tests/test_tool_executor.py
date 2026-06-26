import json

import pytest

from asec.models import ToolRequestCreate
from asec.tools.executor import create_tool_request, run_tool_request


def test_dry_run_tool_succeeds(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "dry_run", {"x": 1}, "."),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 0
    assert json.loads(result.stdout) == {"x": 1}


def test_read_file_under_root_succeeds(conn, config):
    (config.root / "README.md").write_text("hello", encoding="utf-8")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate("tester", "read_file", {"path": "README.md"}, "."),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.stdout == "hello"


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
    assert row["stdout_ref"]
    assert row["stderr_ref"]
    assert row["duration_ms"] >= 0
