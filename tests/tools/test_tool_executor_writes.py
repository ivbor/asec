import json

import pytest

from asec.code_intelligence import assemble_task_context, get_codebase_map, list_code_files, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task
from asec.monitoring.audit import list_events
from asec.tools.executor import create_tool_request
from asec.tools.locks import list_locks
from asec.tools.models import ToolRequestCreate
from asec.worker.worker_subloops import create_worker_subloop

from tests.tools.test_tool_executor import _ready_write_task, _write_task, run_tool_request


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
