from __future__ import annotations

import subprocess
from pathlib import Path

from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task


def create_ready_dispatch_task(
    conn,
    config,
    owned_path: str,
    title: str,
    dependencies: list[str] | None = None,
    acceptance_criteria: list[str] | None = None,
) -> str:
    root = config.root / owned_path
    root.mkdir(parents=True, exist_ok=True)
    (root / "module.py").write_text("VALUE = None\n", encoding="utf-8")
    project = conn.execute("SELECT id FROM projects LIMIT 1").fetchone()
    if project is None:
        project_id = create_project(conn, config, ProjectCreate("Dispatch Project", "Desc", str(config.root)))
    else:
        project_id = project["id"]
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title=title,
            goal=f"Update {owned_path}",
            owner_role="platform",
            owned_paths=[owned_path],
            dependencies=dependencies or [],
            acceptance_criteria=acceptance_criteria or [f"{owned_path} is updated"],
            test_expectations=[],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    conn.commit()
    return task_id


def init_git_repo(root: Path) -> None:
    git(root, "init")
    git(root, "config", "user.email", "test@example.com")
    git(root, "config", "user.name", "Test User")


def git(root: Path, *args: str) -> None:
    completed = subprocess.run(
        ["git", "-C", str(root), *args],
        capture_output=True,
        text=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr or completed.stdout


def copy_worker_prompt(config) -> None:
    source_prompt = Path(__file__).resolve().parents[2] / "prompts" / "general_software_engineer.md"
    (config.prompts_dir / "general_software_engineer.md").write_text(
        source_prompt.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
