from __future__ import annotations

import asyncio
import json

from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task, get_task
from asec.worker.tool_loop import execute_reported_tool_requests


def test_worker_tool_loop_persists_browser_automation_request_and_waits_for_approval(conn, config):
    project_id = create_project(conn, config, ProjectCreate("GUI Tool", "Validate browser tool", "."))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Validate local GUI",
            goal="Request browser automation for GUI validation",
            owner_role="frontend_engineer",
            owned_paths=["asec/interfaces/gui"],
            acceptance_criteria=["GUI is visually validated"],
            required_capabilities=["browser_automation"],
        ),
    )
    task = get_task(conn, task_id)

    request_ids, failures, traces = asyncio.run(
        execute_reported_tool_requests(
            conn,
            config,
            task=task,
            requests=[
                {
                    "tool_name": "browser_automation",
                    "arguments": {"route": "/", "viewports": [375, 1200]},
                    "working_directory": ".",
                }
            ],
            actor="worker",
        )
    )

    row = conn.execute(
        "SELECT tool_name, status, approval_status, permission_class FROM tool_requests WHERE id = ?",
        (request_ids[0],),
    ).fetchone()

    assert len(request_ids) == 1
    assert failures == [f"tool request {request_ids[0]} requires operator approval"]
    assert dict(row) == {
        "tool_name": "browser_automation",
        "status": "waiting_for_approval",
        "approval_status": "required",
        "permission_class": "browser_automation",
    }
    assert traces[0].request_id == request_ids[0]
    assert traces[0].tool_name == "browser_automation"
    assert traces[0].status == "approval_required"
    assert traces[0].policy_outcome["kind"] == "needs_operator"


def test_worker_tool_loop_executes_dependency_provider_before_browser_approval(conn, config):
    project_id = create_project(conn, config, ProjectCreate("GUI Tool", "Validate browser tool", "."))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Validate local GUI with dependencies",
            goal="Collect local-server evidence before requesting browser automation",
            owner_role="frontend_engineer",
            owned_paths=["asec/interfaces/gui"],
            acceptance_criteria=["GUI is visually validated"],
            required_capabilities=["browser_automation"],
        ),
    )
    task = get_task(conn, task_id)

    request_ids, failures, traces = asyncio.run(
        execute_reported_tool_requests(
            conn,
            config,
            task=task,
            requests=[
                {
                    "tool_name": "dry_run",
                    "arguments": {"provider": "local_process_server", "status": "available"},
                    "working_directory": ".",
                },
                {
                    "tool_name": "browser_automation",
                    "arguments": {
                        "route": "/",
                        "viewports": [375],
                        "dependencies": [
                            {
                                "name": "local_server",
                                "status": "available",
                                "provider": "local_process_server",
                                "details": "validated by prior supervised dry_run provider check",
                            },
                            {
                                "name": "browser_automation_runtime",
                                "status": "available",
                                "provider": "browser_fixture",
                            },
                        ],
                    },
                    "working_directory": ".",
                },
            ],
            actor="worker",
        )
    )

    browser_row = conn.execute(
        "SELECT tool_name, arguments, status, approval_status FROM tool_requests WHERE id = ?",
        (request_ids[1],),
    ).fetchone()
    browser_arguments = json.loads(browser_row["arguments"])

    assert len(request_ids) == 2
    assert traces[0].tool_name == "dry_run"
    assert traces[0].status == "succeeded"
    assert traces[1].tool_name == "browser_automation"
    assert traces[1].status == "approval_required"
    assert failures == [f"tool request {request_ids[1]} requires operator approval"]
    assert browser_row["status"] == "waiting_for_approval"
    assert browser_arguments["dependencies"][0] == {
        "name": "local_server",
        "status": "available",
        "provider": "local_process_server",
        "details": "validated by prior supervised dry_run provider check",
    }
