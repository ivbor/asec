from asec.audit import list_events
from asec.code_intelligence import list_codebase_maps
from asec.models import ProjectCreate
from asec.projects import create_project, list_projects


def test_project_can_be_created_and_audited(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Test", "Desc", "."))
    rows = list_projects(conn)
    assert rows[0]["id"] == project_id
    events = list_events(conn)
    event_types = [event["event_type"] for event in events]
    assert "project.created" in event_types
    assert "codebase_map.created" in event_types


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
