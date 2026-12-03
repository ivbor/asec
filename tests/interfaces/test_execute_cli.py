import json
import asyncio

import pytest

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


def test_execute_cli_creates_project_task_and_runs_serial_inspect_prepare_only(conn, config, capsys):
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
    assert output["execution_mode"] == "serial_decision_graph"
    assert output["steps"] == [{
        "choice": "inspect",
        "worker_run_id": None,
        "verification_artifact_id": None,
        "request_artifact_id": None,
    }]
    assert output["case"]["available_choices"] == ["implement"]
    assert list_projects(conn)[0]["id"] == output["project_id"]
    task = get_task(conn, output["task_id"])
    assert task["title"] == "Update pkg module behavior"
    assert task["status"] == "planned"
    assert json.loads(task["owned_paths"]) == ["pkg"]
    assert json.loads(task["acceptance_criteria"]) == ["module behavior is updated"]


def test_execute_cli_requires_a_declared_verifier_for_live_serial_execution(config):
    parser = build_parser()
    args = parser.parse_args(
        [
            "--root", str(config.root), "execute", "--repo-path", str(config.root),
            "--task", "Update pkg module behavior", "--owned-path", "pkg",
        ]
    )

    with pytest.raises(SystemExit, match="--test is required"):
        asyncio.run(args.func(args))
