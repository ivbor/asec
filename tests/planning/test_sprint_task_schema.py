import pytest

from asec.planning.models import SprintTaskCandidateCreate


def test_sprint_task_candidate_schema_exists(conn):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
        ("sprint_task_candidates",),
    ).fetchone()
    columns = {
        column["name"]
        for column in conn.execute("PRAGMA table_info(sprint_task_candidates)").fetchall()
    }

    assert row["name"] == "sprint_task_candidates"
    assert {
        "id",
        "sprint_plan_id",
        "project_id",
        "team_boundary_id",
        "title",
        "goal",
        "owner_role",
        "owned_paths",
        "dependencies",
        "required_capabilities",
        "acceptance_criteria",
        "test_expectations",
        "risk_notes",
        "promoted_task_id",
        "status",
        "created_at",
        "updated_at",
    }.issubset(columns)


def test_sprint_task_candidate_model_validates_dispatch_fields():
    candidate = SprintTaskCandidateCreate(
        sprint_plan_id="sprint-plan-1",
        project_id="project-1",
        title="Add sprint plan persistence",
        goal="Create deterministic sprint plan storage",
        owner_role="platform",
        owned_paths=["asec/sprint_plans.py"],
        acceptance_criteria=["sprint plan can be persisted"],
        test_expectations=["pytest tests/test_sprint_plans.py"],
        team_boundary_id="boundary-1",
        dependencies=["architecture revision exists"],
        required_capabilities=["sqlite"],
        risk_notes=["schema drift"],
    )

    assert candidate.validate() is candidate


def test_sprint_task_candidate_model_rejects_missing_required_lists():
    with pytest.raises(ValueError, match="owned_paths"):
        SprintTaskCandidateCreate(
            sprint_plan_id="sprint-plan-1",
            project_id="project-1",
            title="Add sprint plan persistence",
            goal="Create deterministic sprint plan storage",
            owner_role="platform",
            owned_paths=[],
            acceptance_criteria=["sprint plan can be persisted"],
            test_expectations=["pytest tests/test_sprint_plans.py"],
        ).validate()
    with pytest.raises(ValueError, match="acceptance_criteria"):
        SprintTaskCandidateCreate(
            sprint_plan_id="sprint-plan-1",
            project_id="project-1",
            title="Add sprint plan persistence",
            goal="Create deterministic sprint plan storage",
            owner_role="platform",
            owned_paths=["asec/sprint_plans.py"],
            acceptance_criteria=[],
            test_expectations=["pytest tests/test_sprint_plans.py"],
        ).validate()
    with pytest.raises(ValueError, match="test_expectations"):
        SprintTaskCandidateCreate(
            sprint_plan_id="sprint-plan-1",
            project_id="project-1",
            title="Add sprint plan persistence",
            goal="Create deterministic sprint plan storage",
            owner_role="platform",
            owned_paths=["asec/sprint_plans.py"],
            acceptance_criteria=["sprint plan can be persisted"],
            test_expectations=[],
        ).validate()
