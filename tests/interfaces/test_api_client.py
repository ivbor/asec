from __future__ import annotations

import asyncio

import pytest

from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.interfaces.api.client import LocalApiClient, LocalApiError
from asec.runtime.app import AppContext


def test_local_api_client_returns_success_body(config):
    client = LocalApiClient(AppContext(config))

    assert asyncio.run(client.health()) == {"status": "ok"}
    assert asyncio.run(client.request("GET", "/health")) == {"status": "ok"}


def test_local_api_client_raises_stable_error(config):
    client = LocalApiClient(AppContext(config))

    with pytest.raises(LocalApiError, match="route not found") as exc:
        asyncio.run(client.request("GET", "/missing"))

    assert exc.value.status == 404
    assert exc.value.code == "not_found"
    assert exc.value.message == "route not found"


def test_local_api_client_exposes_common_public_workflow_helpers(conn, config):
    client = LocalApiClient(AppContext(config))

    created = asyncio.run(
        client.create_project({
            "name": "Client Project",
            "description": "Created by helper",
            "repo_path": ".",
        })
    )

    assert created["project_id"]
    assert any(project["id"] == created["project_id"] for project in asyncio.run(client.projects())["projects"])


def test_local_api_client_exposes_run_job_batch_helper(config):
    client = LocalApiClient(AppContext(config))

    asyncio.run(client.init())
    assert asyncio.run(client.execute_queued_runs({"max_ticks": 1})) == {"executed": [], "failed": []}


def test_local_api_client_builds_query_strings_and_escapes_path_segments(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Client Query", "Desc", "."))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Client Task",
            goal="Exercise local client query helpers",
            owner_role="engineering_lead",
            owned_paths=["asec"],
            acceptance_criteria=["task can be inspected"],
        ),
    )
    conn.commit()
    client = LocalApiClient(AppContext(config))

    task = asyncio.run(client.task(task_id, project_id=project_id))
    with pytest.raises(LocalApiError) as missing:
        asyncio.run(client.task("missing/task", project_id=project_id))

    assert task["task"]["id"] == task_id
    assert missing.value.status == 404
    assert missing.value.code == "not_found"
    assert "missing%2Ftask" in missing.value.message
