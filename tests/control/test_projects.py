from asec.monitoring.audit import list_events
from asec.code_intelligence import list_codebase_maps
from asec.control.models import ProjectCreate
from asec.control.projects import create_project, list_projects
from asec.review.quality_benchmarks import get_project_regression_benchmarks


def test_project_can_be_created_and_audited(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Test", "Desc", "."))
    rows = list_projects(conn)
    assert rows[0]["id"] == project_id
    events = list_events(conn)
    event_types = [event["event_type"] for event in events]
    assert "project.created" in event_types
    assert "codebase_map.created" in event_types
    assert "quality_benchmark.defined" in event_types


def test_project_creation_initializes_engineering_lead_quality_benchmark(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Benchmarked", "Desc", "."))

    benchmark = get_project_regression_benchmarks(conn, project_id)

    assert benchmark["source"] == "project_quality_benchmarks"
    assert benchmark["coverage"]["command"] == [
        ".venv/bin/python",
        "-m",
        "pytest",
        "--cov=asec",
        "--cov-report=term-missing:skip-covered",
        "-q",
    ]
    assert benchmark["coverage"]["minimum_percent"] == 88
    assert benchmark["coverage"]["timeout_seconds"] == 120
    assert benchmark["coverage"]["created_by"] == "engineering_lead"
    assert benchmark["coverage"]["lifecycle"] == "initial_scaffolding"


def test_project_creation_initializes_empty_codebase_map(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Mapped", "Desc", "."))

    maps = list_codebase_maps(conn, project_id=project_id)

    assert len(maps) == 1
    codebase_map = maps[0]
    project = list_projects(conn)[0]
    assert codebase_map["project_id"] == project_id
    assert codebase_map["repo_path"] == project["repo_path"]
    assert codebase_map["status"] == "empty"
    assert codebase_map["languages"] == []
    assert codebase_map["frameworks"] == []
    assert codebase_map["source_roots"] == []
    assert codebase_map["test_roots"] == []
    assert codebase_map["ignored_paths"] == []
    assert codebase_map["generated_paths"] == []
    assert codebase_map["unsupported_paths"] == []
    assert codebase_map["entry_points"] == []
    assert codebase_map["ownership_hints"] == []
    assert codebase_map["last_scan_at"] is None
