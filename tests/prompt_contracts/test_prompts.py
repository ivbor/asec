from pathlib import Path

from asec.runtime.config import Config
from asec.storage.db import connect, init_db
from asec.prompt_contracts.registry import list_prompts, register_prompt_seeds


def test_prompt_seeds_register_as_seed(conn, config):
    ids = register_prompt_seeds(conn, config)
    rows = list_prompts(conn)
    assert ids
    assert rows[0]["status"] == "draft"
    assert rows[0]["role"] == "project_manager"
    assert rows[0]["version"] == "current"
    assert "evaluation_status" not in rows[0].keys()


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

    assert rows["software_architect"]["version"] == "current"
    assert rows["software_architect"]["status"] == "draft"
    assert "evaluation_status" not in rows["software_architect"].keys()
    assert rows["engineering_lead"]["version"] == "current"
    assert rows["engineering_lead"]["status"] == "draft"
    assert "evaluation_status" not in rows["engineering_lead"].keys()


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

    assert rows["sprint_planner"]["version"] == "current"
    assert rows["sprint_planner"]["status"] == "draft"
    assert "evaluation_status" not in rows["sprint_planner"].keys()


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

    assert rows["general_software_engineer"]["version"] == "current"
    assert rows["general_software_engineer"]["status"] == "draft"
    assert "evaluation_status" not in rows["general_software_engineer"].keys()


def test_team_and_team_lead_prompt_registers_as_static_checked_draft(tmp_path):
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()
    source = Path("prompts") / "team_and_team_lead.md"
    (prompts_dir / "team_and_team_lead.md").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    config = Config.from_root(tmp_path)
    init_db(config)
    connection = connect(config)
    try:
        register_prompt_seeds(connection, config)
        rows = {row["role"]: row for row in list_prompts(connection)}
    finally:
        connection.close()

    assert rows["team_and_team_lead"]["version"] == "current"
    assert rows["team_and_team_lead"]["status"] == "draft"
    assert "evaluation_status" not in rows["team_and_team_lead"].keys()


def test_team_and_team_lead_prompt_includes_local_review_quality_bar():
    text = Path("prompts/team_and_team_lead.md").read_text(encoding="utf-8")

    assert "TEAM AND TEAM LEAD PROMPT" in text
    assert "Maintainability and Readability Bar" in text
    assert "maintainability_readability_findings" in text
    assert "maintainability_readability_summary" in text
    assert "single-use abstractions" in text
