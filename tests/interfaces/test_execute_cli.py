import json
import asyncio

from asec.cli import build_parser
from asec.control.projects import list_projects
from asec.control.tasks import get_task


def test_execute_cli_is_registered():
    parser = build_parser()

    args = parser.parse_args(
        [
            "execute",
            "--repo-path",
            ".",
            "--task",
            "Make the program usable",
            "--title",
            "Usable program",
            "--owned-path",
            "asec",
            "--acceptance",
            "graph runs",
            "--model",
            "gpt-5-codex",
            "--prepare-only",
        ]
    )

    assert args.func.__name__ == "cmd_execute"
    assert args.repo_path == "."
    assert args.task == "Make the program usable"
    assert args.title == "Usable program"
    assert args.owned_path == ["asec"]
    assert args.acceptance == ["graph runs"]
    assert args.model == "gpt-5-codex"
    assert args.prepare_only is True


def test_execute_cli_creates_project_task_and_runs_graph_prepare_only(conn, config, capsys):
    parser = build_parser()
    args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "execute",
            "--repo-path",
            str(config.root),
            "--task",
            "Update pkg module behavior",
            "--owned-path",
            "pkg",
            "--acceptance",
            "module behavior is updated",
            "--prepare-only",
        ]
    )

    asyncio.run(args.func(args))

    output = json.loads(capsys.readouterr().out)
    assert output["task_status"] == "ready"
    assert len(output["results"]) == 1
    assert [action["action_type"] for action in output["results"][0]["actions"]] == [
        "code_map.scan",
        "task_context.assemble",
        "task.ready",
    ]
    assert list_projects(conn)[0]["id"] == output["project_id"]
    task = get_task(conn, output["task_id"])
    assert task["title"] == "Update pkg module behavior"
    assert task["status"] == "ready"
    assert json.loads(task["owned_paths"]) == ["pkg"]
    assert json.loads(task["acceptance_criteria"]) == ["module behavior is updated"]
