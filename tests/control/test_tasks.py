import asyncio

import pytest

from asec.control.capabilities import upsert_capability
from asec.monitoring.audit import list_events
from asec.control.approvals import create_approval
from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ApprovalCreate, ProjectCreate, TaskCreate
from asec.review.models import FailureCreate, ReviewCreate
from asec.review.failures import create_failure
from asec.review.storage.repositories.failures import get_failure
from asec.control.projects import create_project
from asec.review.reviews import create_review
from asec.control.states import transition_task, validate_worker_dispatch_readiness
from asec.control.tasks import create_task, get_task
from asec.tools.executor import create_tool_request, run_tool_request as run_tool_request_call
from asec.tools.models import ToolRequestCreate


def run_tool_request(*args, **kwargs):
    return asyncio.run(run_tool_request_call(*args, **kwargs))


def make_project(conn, config):
    return create_project(conn, config, ProjectCreate("Test", "Desc", str(config.root)))


def assemble_ready_context(conn, config, project_id, task_id):
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)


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


def test_global_capability_allows_ready(conn, config):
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
    upsert_capability(
        conn,
        project_id=None,
        name="pytest",
        kind="test_runner",
        status="available",
    )

    transition_task(conn, config, task_id=task_id, new_status="ready")

    assert get_task(conn, task_id)["status"] == "ready"


def test_missing_capability_waiver_allows_ready_for_implementation_work(conn, config):
    project_id = make_project(conn, config)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Install test runner",
            goal="Implement missing pytest capability",
            owner_role="platform",
            owned_paths=["pyproject.toml"],
            acceptance_criteria=["pytest capability is available"],
            required_capabilities=["pytest"],
        ),
    )
    create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="capability_waiver",
            target_id=task_id,
            project_id=project_id,
            decision="approved",
            actor="lead",
            reason="task is allowed to implement the missing test runner",
            metadata={"capability": "pytest", "action": "implement_missing_capability"},
        ),
    )

    transition_task(conn, config, task_id=task_id, new_status="ready")

    assert get_task(conn, task_id)["status"] == "ready"


def test_missing_capability_waiver_allows_ready_for_alternative_analysis(conn, config):
    project_id = make_project(conn, config)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Find hosted database alternative",
            goal="Analyze alternatives because local database is not allowed",
            owner_role="platform",
            owned_paths=["docs"],
            acceptance_criteria=["alternative is documented"],
            required_capabilities=["postgres"],
        ),
    )
    create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="capability_waiver",
            target_id=task_id,
            project_id=project_id,
            decision="approved",
            actor="lead",
            reason="system is not allowed to possess database credentials",
            metadata={"capability": "postgres", "action": "analyze_alternatives"},
        ),
    )

    transition_task(conn, config, task_id=task_id, new_status="ready")

    assert get_task(conn, task_id)["status"] == "ready"


def test_missing_capability_waiver_requires_reason_and_action(conn, config):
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
    create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="capability_waiver",
            target_id=task_id,
            project_id=project_id,
            decision="approved",
            actor="lead",
            reason="waiver without execution action",
            metadata={"capability": "pytest"},
        ),
    )
    create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="capability_waiver",
            target_id=task_id,
            project_id=project_id,
            decision="approved",
            actor="lead",
            reason="",
            metadata={"capability": "pytest", "action": "implement_missing_capability"},
        ),
    )

    with pytest.raises(ValueError, match="explicit waiver: pytest"):
        transition_task(conn, config, task_id=task_id, new_status="ready")


def test_merge_requires_approval(conn, config):
    project_id = make_project(conn, config)
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], ["works"]),
    )
    transition_task(conn, config, task_id=task_id, new_status="ready")
    assemble_ready_context(conn, config, project_id, task_id)
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")
    with pytest.raises(ValueError, match="without approval"):
        transition_task(conn, config, task_id=task_id, new_status="merged")
    create_review(conn, ReviewCreate(task_id=task_id, reviewer_role="lead", verdict="approve"), config=config)
    transition_task(conn, config, task_id=task_id, new_status="merged")
    assert get_task(conn, task_id)["status"] == "merged"


def test_standalone_ready_task_can_dispatch_with_warning(conn, config):
    project_id = make_project(conn, config)
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], ["works"]),
    )
    transition_task(conn, config, task_id=task_id, new_status="ready")
    assemble_ready_context(conn, config, project_id, task_id)

    readiness = validate_worker_dispatch_readiness(conn, task_id)
    transition_task(conn, config, task_id=task_id, new_status="running")

    assert readiness == {
        "task_id": task_id,
        "project_id": project_id,
        "sprint_plan_id": None,
        "ready": True,
        "warnings": ["task is not linked to a sprint plan"],
    }
    assert get_task(conn, task_id)["status"] == "running"


def test_worker_dispatch_requires_assembled_code_intelligence_context(conn, config):
    project_id = make_project(conn, config)
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], ["works"]),
    )
    transition_task(conn, config, task_id=task_id, new_status="ready")

    with pytest.raises(ValueError, match="assembled code intelligence context bundle"):
        validate_worker_dispatch_readiness(conn, task_id)
    with pytest.raises(ValueError, match="assembled code intelligence context bundle"):
        transition_task(conn, config, task_id=task_id, new_status="running")


def test_worker_dispatch_blocks_sprint_task_without_approved_sprint_plan(conn, config):
    project_id = make_project(conn, config)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            sprint_id="missing-plan",
            title="Task",
            goal="Do it",
            owner_role="engineer",
            owned_paths=["asec"],
            acceptance_criteria=["works"],
        ),
    )
    transition_task(conn, config, task_id=task_id, new_status="ready")
    assemble_ready_context(conn, config, project_id, task_id)

    with pytest.raises(ValueError, match="sprint plan not found"):
        transition_task(conn, config, task_id=task_id, new_status="running")


def test_merge_requires_passing_test_evidence_when_task_declares_tests(conn, config):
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
            test_expectations=["pytest --version"],
        ),
    )
    transition_task(conn, config, task_id=task_id, new_status="ready")
    assemble_ready_context(conn, config, project_id, task_id)
    transition_task(conn, config, task_id=task_id, new_status="running")
    transition_task(conn, config, task_id=task_id, new_status="needs_review")
    create_review(conn, ReviewCreate(task_id=task_id, reviewer_role="lead", verdict="approve"), config=config)
    with pytest.raises(ValueError, match="test evidence"):
        transition_task(conn, config, task_id=task_id, new_status="merged")
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            "tester",
            "test_command",
            {"command": ["python", "-m", "pytest", "--version"]},
            ".",
            task_id=task_id,
        ),
    )
    result = run_tool_request(conn, config, request_id)
    assert result.exit_code == 0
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
    row = get_failure(conn, failure_id)
    assert row["category"] == "test_failure"
    assert row["resolution_strategy"] == "retry_same_task"
    event_types = [event["event_type"] for event in list_events(conn, limit=10)]
    assert "failure.created" in event_types
