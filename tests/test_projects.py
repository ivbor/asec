from asec.audit import list_events
from asec.models import ProjectCreate
from asec.projects import create_project, list_projects


def test_project_can_be_created_and_audited(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Test", "Desc", "."))
    rows = list_projects(conn)
    assert rows[0]["id"] == project_id
    events = list_events(conn)
    assert events[0]["event_type"] == "project.created"

