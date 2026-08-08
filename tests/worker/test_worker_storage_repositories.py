from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.control.models import ProjectCreate, TaskCreate
from asec.worker.models import WorkerRunCreate
from asec.monitoring.artifacts import now
from asec.worker.path_expansions import PathExpansionRequestCreate, create_path_expansion_request
from asec.worker.storage.repositories.path_expansions import get_path_expansion_request as get_path_expansion_request_row
from asec.worker.storage.repositories.worker_dispatcher import get_sprint_worker_run as get_sprint_worker_run_row
from asec.worker.storage.repositories.worker_dispatcher import insert_sprint_worker_run
from asec.worker.storage.repositories.worker_execution import get_worker_run_invocation_ids
from asec.worker.storage.repositories.worker_execution import update_worker_run_invocation_ids
from asec.worker.storage.repositories.worker_subloops import get_worker_subloop, list_worker_subloops
from asec.worker.storage.repositories.worker_teams import get_worker_team as get_worker_team_row
from asec.worker.storage.repositories.worker_teams import get_worker_team_task as get_worker_team_task_row
from asec.worker.storage.repositories.workers import get_worker_run as get_worker_run_row
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_subloops import create_worker_subloop
from asec.worker.worker_teams import create_worker_team, create_worker_team_tasks
from asec.worker.workers import create_worker_run
from tests.worker.test_workers import create_ready_task_with_context


def test_worker_subloop_repository_reads_created_subloop(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Subloop", "Desc", "."))
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], ["works"]),
    )
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)

    assert get_worker_subloop(conn, subloop_id)["task_id"] == task_id
    assert [
        subloop["id"] for subloop in list_worker_subloops(conn, clauses=["project_id = ?"], params=[project_id])
    ] == [subloop_id]


def test_worker_repository_reads_created_run(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    worker_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))

    assert get_worker_run_row(conn, worker_run_id)["task_id"] == task_id


def test_worker_team_repository_reads_created_team_and_task(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Slice",
                goal="Do one slice",
                owned_paths=["asec"],
                acceptance_criteria=["slice works"],
            )
        ],
    )

    assert get_worker_team_row(conn, team_id)["task_id"] == task_id
    assert get_worker_team_task_row(conn, team_task_ids[0])["worker_team_id"] == team_id


def test_dispatcher_repository_reads_created_sprint_worker_run(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Dispatch", "Desc", "."))
    sprint_worker_run_id = "dispatch-run-1"
    insert_sprint_worker_run(
        conn,
        sprint_worker_run_id=sprint_worker_run_id,
        project_id=project_id,
        sprint_plan_id=None,
        max_workers=1,
        started_by="test",
        started_at=now(),
        metadata_json="{}",
    )

    assert get_sprint_worker_run_row(conn, sprint_worker_run_id)["status"] == "running"


def test_path_expansion_repository_reads_created_request(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    worker_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    request_id = create_path_expansion_request(
        conn,
        config,
        PathExpansionRequestCreate(
            task_id=task_id,
            worker_run_id=worker_run_id,
            requested_paths=["pkg/extra.py"],
            reason="Needed because the deliverable requires importing a companion module.",
        ),
    )

    assert get_path_expansion_request_row(conn, request_id)["task_id"] == task_id


def test_worker_execution_repository_updates_invocation_ids(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    worker_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))

    update_worker_run_invocation_ids(conn, worker_run_id=worker_run_id, model_invocation_ids_json='["inv-1"]')

    assert get_worker_run_invocation_ids(conn, worker_run_id)["model_invocation_ids"] == '["inv-1"]'
