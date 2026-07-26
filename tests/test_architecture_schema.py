import pytest

from asec.models import (
    ArchitectureDecisionCreate,
    ArchitecturePackageCreate,
    ArchitecturePackageRevisionCreate,
    ArchitectureReviewCreate,
    TeamBoundaryCreate,
)


def test_phase_2_schema_tables_exist(conn):
    table_names = {
        row["name"]
        for row in conn.execute(
            "SELECT name FROM sqlite_master WHERE type = 'table' AND name IN (?, ?, ?)",
            ("architecture_packages", "architecture_reviews", "team_boundaries"),
        ).fetchall()
    }
    assert table_names == {"architecture_packages", "architecture_reviews", "team_boundaries"}


def test_architecture_package_model_requires_core_fields():
    package = ArchitecturePackageCreate(
        project_id="project-1",
        summary="Local architecture package",
        stack_direction="Python CLI",
        data_model_direction="SQLite tables",
        api_boundaries=["CLI boundary"],
        testing_strategy="pytest",
        security_assumptions=["local supervised execution"],
    )
    assert package.validate() is package
    with pytest.raises(ValueError, match="api_boundaries"):
        ArchitecturePackageCreate(
            project_id="project-1",
            summary="Local architecture package",
            stack_direction="Python CLI",
            data_model_direction="SQLite tables",
            api_boundaries=[],
            testing_strategy="pytest",
            security_assumptions=["local supervised execution"],
        ).validate()


def test_architecture_decision_model_requires_alternatives():
    decision = ArchitectureDecisionCreate(
        project_id="project-1",
        title="Use SQLite",
        context="Local supervised MVP",
        decision="Use SQLite for structured state",
        consequences="Simple local persistence",
        alternatives_considered=["JSON files", "Postgres"],
    )
    assert decision.validate() is decision
    with pytest.raises(ValueError, match="alternatives_considered"):
        ArchitectureDecisionCreate(
            project_id="project-1",
            title="Use SQLite",
            context="Local supervised MVP",
            decision="Use SQLite for structured state",
            consequences="Simple local persistence",
            alternatives_considered=[],
        ).validate()


def test_architecture_review_and_team_boundary_models_validate():
    review = ArchitectureReviewCreate(
        architecture_package_id="package-1",
        reviewer_role="engineering_lead",
        verdict="approve",
    )
    boundary = TeamBoundaryCreate(
        architecture_package_id="package-1",
        name="Platform",
        responsibilities=["Control plane"],
        owned_paths=["asec"],
        interfaces=["CLI"],
    )
    assert review.validate() is review
    assert boundary.validate() is boundary
    with pytest.raises(ValueError, match="interfaces"):
        TeamBoundaryCreate(
            architecture_package_id="package-1",
            name="Platform",
            responsibilities=["Control plane"],
            owned_paths=["asec"],
            interfaces=[],
        ).validate()


def test_phase_3_architecture_revision_schema_and_model(conn):
    row = conn.execute(
        "SELECT name FROM sqlite_master WHERE type = 'table' AND name = ?",
        ("architecture_package_revisions",),
    ).fetchone()
    revision = ArchitecturePackageRevisionCreate(
        architecture_package_id="package-1",
        supersedes_package_id="package-0",
    )

    assert row["name"] == "architecture_package_revisions"
    assert revision.validate() is revision
