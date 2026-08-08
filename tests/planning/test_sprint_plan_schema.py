import pytest

from asec.planning.models import SprintPlanCreate


def test_sprint_plan_schema_exists(conn):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
        ("sprint_plans",),
    ).fetchone()
    columns = {
        column["name"]
        for column in conn.execute("PRAGMA table_info(sprint_plans)").fetchall()
    }

    assert row["name"] == "sprint_plans"
    assert {
        "id",
        "project_id",
        "architecture_package_id",
        "architecture_revision_id",
        "number",
        "goal",
        "status",
        "task_candidate_ids",
        "capacity_budget",
        "token_budget",
        "approved_by",
        "approved_at",
        "created_at",
        "updated_at",
    }.issubset(columns)


def test_sprint_plan_model_validates_core_fields():
    plan = SprintPlanCreate(
        project_id="project-1",
        architecture_package_id="package-1",
        architecture_revision_id="revision-1",
        number=1,
        goal="Build the first supervised sprint",
        token_budget=1000,
    )

    assert plan.validate() is plan


def test_sprint_plan_model_rejects_invalid_number_and_budget():
    with pytest.raises(ValueError, match="number"):
        SprintPlanCreate(
            project_id="project-1",
            architecture_package_id="package-1",
            architecture_revision_id="revision-1",
            number=0,
            goal="Build the first supervised sprint",
        ).validate()
    with pytest.raises(ValueError, match="token_budget"):
        SprintPlanCreate(
            project_id="project-1",
            architecture_package_id="package-1",
            architecture_revision_id="revision-1",
            number=1,
            goal="Build the first supervised sprint",
            token_budget=0,
        ).validate()
