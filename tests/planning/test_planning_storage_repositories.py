from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.control.models import ProjectCreate
from asec.planning.models import ArchitecturePackageRevisionCreate, RequirementsUpdate
from asec.control.models import TaskCreate
from asec.planning.models import SprintTaskCandidateCreate, TeamBoundaryCreate
from asec.monitoring.artifacts import now
from asec.planning.architecture import approve_architecture_package, create_architecture_decision
from asec.planning.architecture import create_architecture_package
from asec.planning.architecture_reviews import create_architecture_review
from asec.planning.architecture_versions import create_architecture_package_revision
from asec.planning.requirements import update_requirements
from asec.planning.sprint_tasks import create_sprint_task_candidate
from asec.planning.storage.repositories.architecture import get_architecture_decision as get_architecture_decision_row
from asec.planning.storage.repositories.architecture import get_architecture_package as get_architecture_package_row
from asec.planning.storage.repositories.architecture import get_architecture_package_revision as get_architecture_revision_row
from asec.planning.storage.repositories.architecture import list_architecture_reviews as list_architecture_review_rows
from asec.planning.storage.repositories.requirements import get_pm_interview_turn, get_requirements_for_project
from asec.planning.storage.repositories.requirements import insert_pm_interview_turn, list_pm_interview_turns
from asec.planning.storage.repositories.requirements import list_requirements_history_for_project
from asec.planning.storage.repositories.sprint_planning import get_approved_architecture_package_approval
from asec.planning.storage.repositories.sprint_planning import get_architecture_package, get_requirements_approval_status
from asec.planning.storage.repositories.sprint_work import get_sprint_plan as get_sprint_plan_row
from asec.planning.storage.repositories.sprint_work import get_sprint_task_candidate as get_sprint_task_candidate_row
from asec.planning.storage.repositories.sprint_work import get_team_boundary as get_team_boundary_row
from asec.planning.team_boundaries import create_team_boundary
from tests.planning.test_architecture import approve_project_requirements, decision_create, package_create, review_create
from tests.planning.test_sprint_planning import make_approved_package as make_sprint_planning_ready_package
from tests.planning.test_sprint_tasks import make_sprint_plan


def test_requirements_repository_reads_requirements_history_and_interview_turns(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Requirements Repo", "Desc", "."))
    update_requirements(conn, config, RequirementsUpdate(project_id=project_id, target_users=["operator"]))

    requirements = get_requirements_for_project(conn, project_id)
    history = list_requirements_history_for_project(conn, project_id)

    assert "operator" in requirements["target_users"]
    assert [row["change_type"] for row in history] == ["update"]

    timestamp = now()
    insert_pm_interview_turn(
        conn,
        turn_id="turn-1",
        project_id=project_id,
        question="Who uses it?",
        answer=None,
        source="pm",
        created_at=timestamp,
        answered_at=None,
    )

    assert get_pm_interview_turn(conn, "turn-1")["question"] == "Who uses it?"
    assert [row["id"] for row in list_pm_interview_turns(conn, project_id)] == ["turn-1"]


def test_architecture_repository_reads_package_decision_review_and_revision(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Architecture Repo", "Desc", "."))
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))
    decision_id = create_architecture_decision(conn, config, decision_create(project_id))
    review_id = create_architecture_review(conn, config, review_create(package_id))
    approve_architecture_package(conn, config, package_id, actor="lead")
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )

    assert get_architecture_package_row(conn, package_id)["project_id"] == project_id
    assert get_architecture_decision_row(conn, decision_id)["project_id"] == project_id
    assert list_architecture_review_rows(conn, package_id)[0]["id"] == review_id
    assert get_architecture_revision_row(conn, revision_id)["architecture_package_id"] == package_id


def test_sprint_work_repository_reads_plan_candidate_and_team_boundary(conn, config):
    project_id, package_id, plan_id = make_sprint_plan(conn, config)
    boundary_id = create_team_boundary(
        conn,
        config,
        TeamBoundaryCreate(
            architecture_package_id=package_id,
            name="Platform",
            responsibilities=["Persistence"],
            owned_paths=["asec"],
            interfaces=["SQLite"],
        ),
    )
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            team_boundary_id=boundary_id,
            title="Add sprint persistence",
            goal="Persist sprint task candidates.",
            owner_role="platform",
            owned_paths=["asec/planning"],
            acceptance_criteria=["candidate is persisted"],
            test_expectations=["pytest tests/planning"],
        ),
    )

    assert get_sprint_plan_row(conn, plan_id)["project_id"] == project_id
    assert get_team_boundary_row(conn, boundary_id)["architecture_package_id"] == package_id
    assert get_sprint_task_candidate_row(conn, candidate_id)["team_boundary_id"] == boundary_id


def test_sprint_planning_repository_reads_readiness_inputs(conn, config):
    project_id, package_id = make_sprint_planning_ready_package(conn, config)

    package = get_architecture_package(conn, package_id)
    requirements = get_requirements_approval_status(conn, project_id)
    approval = get_approved_architecture_package_approval(conn, package_id)

    assert package["project_id"] == project_id
    assert requirements["approval_status"] == "approved"
    assert approval is not None
