import pytest

from asec.capabilities import upsert_capability
from asec.audit import list_events
from asec.models import FailureCreate, ProjectCreate, ReviewCreate, TaskCreate
from asec.failures import create_failure
from asec.projects import create_project
from asec.reviews import create_review
from asec.states import transition_task
from asec.tasks import create_task, get_task


def make_project(conn, config):
    return create_project(conn, config, ProjectCreate("Test", "Desc", "."))


def test_task_can_be_created_with_required_fields(conn, config):
    project_id = make_project(conn, config)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Task",
            goal="Do it",
            owner_role="engineer",
            owned_paths=["asec"],
            acceptance_criteria=["works"],
        ),
    )
    assert get_task(conn, task_id)["status"] == "planned"


def test_task_without_acceptance_criteria_is_rejected(conn, config):
    project_id = make_project(conn, config)
    with pytest.raises(ValueError, match="acceptance_criteria"):
        create_task(
            conn,
            config,
            TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], []),
        )


def test_missing_capability_blocks_ready(conn, config):
    project_id = make_project(conn, config)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Task",
            goal="Do it",
            owner_role="engineer",
            owned_paths=["asec"],
            acceptance_criteria=["works"],
            required_capabilities=["pytest"],
        ),
    )
    with pytest.raises(ValueError, match="missing capabilities"):
        transition_task(conn, config, task_id=task_id, new_status="ready")
    upsert_capability(
        conn,
        project_id=project_id,
        name="pytest",
        kind="test_runner",
        status="available",
        config=config,
    )
    transition_task(conn, config, task_id=task_id, new_status="ready")
    assert get_task(conn, task_id)["status"] == "ready"
    event_types = [event["event_type"] for event in list_events(conn, limit=10)]
    assert "task.transitioned" in event_types
    assert "capability.checked" in event_types


def test_merge_requires_approval(conn, config):
    project_id = make_project(conn, config)
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], ["works"]),
    )
    transition_task(conn, config, task_id=task_id, new_status="ready")
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")
    with pytest.raises(ValueError, match="without approval"):
        transition_task(conn, config, task_id=task_id, new_status="merged")
    create_review(conn, ReviewCreate(task_id=task_id, reviewer_role="lead", verdict="approve"), config=config)
    transition_task(conn, config, task_id=task_id, new_status="merged")
    assert get_task(conn, task_id)["status"] == "merged"


def test_failed_task_can_be_classified(conn, config):
    project_id = make_project(conn, config)
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], ["works"]),
    )
    failure_id = create_failure(
        conn,
        FailureCreate(
            task_id=task_id,
            category="test_failure",
            summary="Tests failed",
            resolution_strategy="retry_same_task",
        ),
        config=config,
    )
    row = conn.execute("SELECT * FROM failures WHERE id = ?", (failure_id,)).fetchone()
    assert row["category"] == "test_failure"
    assert row["resolution_strategy"] == "retry_same_task"
    event_types = [event["event_type"] for event in list_events(conn, limit=10)]
    assert "failure.created" in event_types
