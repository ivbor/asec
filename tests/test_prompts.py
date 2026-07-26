from pathlib import Path

from asec.config import Config
from asec.db import connect, init_db
from asec.prompts import list_prompts, register_prompt_seeds


def test_prompt_seeds_register_as_seed(conn, config):
    ids = register_prompt_seeds(conn, config)
    rows = list_prompts(conn)
    assert ids
    assert rows[0]["status"] == "draft"
    assert rows[0]["role"] == "project_manager"
    assert rows[0]["version"] == "pm-v1"
    assert rows[0]["evaluation_status"] == "static_passed"


def test_architecture_prompts_register_as_static_checked_drafts(tmp_path):
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    for name in ["software_architect.md", "engineering_lead.md"]:
        source = Path("prompts") / name
        (prompts_dir / name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    config = Config.from_root(tmp_path)
    init_db(config)
    connection = connect(config)
    try:
        register_prompt_seeds(connection, config)
        rows = {row["role"]: row for row in list_prompts(connection)}
    finally:
        connection.close()

    assert rows["software_architect"]["version"] == "architect-v1"
    assert rows["software_architect"]["status"] == "draft"
    assert rows["software_architect"]["evaluation_status"] == "static_passed"
    assert rows["engineering_lead"]["version"] == "engineering-lead-v1"
    assert rows["engineering_lead"]["status"] == "draft"
    assert rows["engineering_lead"]["evaluation_status"] == "static_passed"


def test_sprint_planner_prompt_registers_as_static_checked_draft(tmp_path):
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    source = Path("prompts") / "sprint_planner.md"
    (prompts_dir / "sprint_planner.md").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    config = Config.from_root(tmp_path)
    init_db(config)
    connection = connect(config)
    try:
        register_prompt_seeds(connection, config)
        rows = {row["role"]: row for row in list_prompts(connection)}
    finally:
        connection.close()

    assert rows["sprint_planner"]["version"] == "sprint-planner-v1"
    assert rows["sprint_planner"]["status"] == "draft"
    assert rows["sprint_planner"]["evaluation_status"] == "static_passed"


def test_worker_prompt_registers_as_static_checked_draft(tmp_path):
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    source = Path("prompts") / "general_software_engineer.md"
    (prompts_dir / "general_software_engineer.md").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    config = Config.from_root(tmp_path)
    init_db(config)
    connection = connect(config)
    try:
        register_prompt_seeds(connection, config)
        rows = {row["role"]: row for row in list_prompts(connection)}
    finally:
        connection.close()

    assert rows["general_software_engineer"]["version"] == "worker-v1"
    assert rows["general_software_engineer"]["status"] == "draft"
    assert rows["general_software_engineer"]["evaluation_status"] == "static_passed"
