from asec.control.models import ProjectCreate
from asec.tools.models import ToolRequestCreate
from asec.control.projects import create_project
from asec.tools.executor import create_tool_request
from asec.tools.storage.repositories.tools import get_tool_request as get_tool_request_row


def test_tool_repository_reads_created_request(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Tool", "Desc", "."))
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            tool_name="dry_run",
            requesting_agent="test",
            working_directory=str(config.root),
            arguments={"ok": True},
            project_id=project_id,
        ),
    )

    assert get_tool_request_row(conn, request_id)["tool_name"] == "dry_run"
