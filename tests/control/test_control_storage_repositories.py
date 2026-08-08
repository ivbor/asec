from asec.control.approvals import create_approval, list_approvals
from asec.control.capability_reports import create_capability_check_report
from asec.control.storage.repositories.capabilities import get_capability_id_by_name, insert_capability, list_capabilities
from asec.control.storage.repositories.capabilities import update_capability
from asec.control.storage.repositories.capability_reports import get_capability_check_report as get_capability_check_report_row
from asec.control.storage.repositories.control_states import get_task_capability_context, get_task_execution_context
from asec.control.storage.repositories.control_states import get_task_status, update_task_status
from asec.control.storage.repositories.tasks import get_task, project_exists
from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.control.models import ApprovalCreate, CapabilityCheckReportCreate, ProjectCreate
from asec.control.models import TaskCreate
from asec.monitoring.artifacts import now
from asec.tools.locks import acquire_lock, list_locks
from tests.planning.test_sprint_tasks import make_sprint_plan


def test_capability_repository_inserts_updates_and_lists(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Capability Repo", "Desc", "."))
    timestamp = now()

    insert_capability(
        conn,
        capability_id="capability-1",
        project_id=project_id,
        name="pytest",
        kind="test_runner",
        status="missing",
        scope=None,
        risk_level="low",
        approval_required=False,
        configured_by=None,
        last_checked_at=timestamp,
    )

    assert get_capability_id_by_name(conn, name="pytest", project_id=project_id) == "capability-1"

    update_capability(
        conn,
        capability_id="capability-1",
        kind="test_runner",
        status="available",
        scope="project",
        risk_level="medium",
        approval_required=True,
        configured_by="operator",
        last_checked_at=timestamp,
    )

    project_capabilities = list_capabilities(conn, project_id)
    assert [row["id"] for row in project_capabilities] == ["capability-1"]
    assert project_capabilities[0]["status"] == "available"
    assert project_capabilities[0]["approval_required"] == 1
    assert [row["id"] for row in list_capabilities(conn)] == ["capability-1"]


def test_task_repository_reads_created_task(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Repo", "Desc", "."))
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], ["works"]),
    )

    assert project_exists(conn, project_id)
    assert get_task(conn, task_id)["title"] == "Task"


def test_control_state_repository_reads_and_updates_task_state(conn, config):
    project_id = create_project(conn, config, ProjectCreate("State Repo", "Desc", "."))
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], ["works"]),
    )

    capability_context = get_task_capability_context(conn, task_id)
    execution_context = get_task_execution_context(conn, task_id)

    assert capability_context["project_id"] == project_id
    assert execution_context["status"] == "planned"
    assert get_task_status(conn, task_id) == "planned"

    update_task_status(conn, task_id=task_id, status="ready", updated_at=now())

    assert get_task_status(conn, task_id) == "ready"


def test_controls_repositories_read_created_approval_and_lock_records(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Controls", "Desc", "."))
    approval_id = create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="task",
            target_id="task-1",
            decision="approved",
            actor="operator",
            project_id=project_id,
        ),
    )

    assert list_approvals(conn, target_type="task", target_id="task-1")[0]["id"] == approval_id
    assert acquire_lock(conn, "project:controls", "test-owner")
    assert list_locks(conn)[0]["key"] == "project:controls"


def test_capability_report_repository_reads_created_report(conn, config):
    project_id, _, plan_id = make_sprint_plan(conn, config)
    report_id = create_capability_check_report(
        conn,
        config,
        CapabilityCheckReportCreate(sprint_plan_id=plan_id),
    )

    row = get_capability_check_report_row(conn, report_id)

    assert row["project_id"] == project_id
    assert row["sprint_plan_id"] == plan_id
