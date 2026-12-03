from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task
import asyncio

from asec.interfaces.api import ApiRequest, handle_api_request_async
from asec.runtime.app import AppContext


def test_api_lists_project_serial_cases(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Cases", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id=project_id, title="Case", goal="Inspect", owner_role="engineer", owned_paths=["src"], acceptance_criteria=["inspected"]),
    )
    conn.commit()

    response = asyncio.run(
        handle_api_request_async(
            AppContext(config),
            ApiRequest(method="GET", target=f"/control-plane/cases?project_id={project_id}&limit=10"),
        )
    )

    assert response.status == 200
    assert response.body["cases"] == [{
        "task_id": task_id,
        "title": "Case",
        "task_status": "planned",
        "available_choices": ["inspect"],
        "verification": "absent",
        "requires_operator_input": False,
        "updated_at": response.body["cases"][0]["updated_at"],
    }]
    assert response.body["pagination"] == {"limit": 10, "offset": 0}


def test_api_exposes_case_activity_tree(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Cases", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id=project_id, title="Case", goal="Inspect", owner_role="engineer", owned_paths=["src"], acceptance_criteria=["inspected"]),
    )
    conn.commit()

    response = asyncio.run(
        handle_api_request_async(
            AppContext(config),
            ApiRequest(method="GET", target=f"/control-plane/cases/{task_id}/activity"),
        )
    )

    assert response.status == 200
    assert response.body["case"]["task_id"] == task_id
    assert response.body["nodes"] == [{
        "id": f"case:{task_id}",
        "parent_id": None,
        "kind": "case",
        "summary": "Inspect",
        "status": "absent",
        "at": None,
    }]


def test_api_serves_local_case_activity_dashboard(config):
    response = asyncio.run(handle_api_request_async(AppContext(config), ApiRequest(method="GET", target="/gui")))
    assert response.status == 200
    assert response.content_type.startswith("text/html")
    assert b"Case activity" in response.raw_body
