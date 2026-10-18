import asyncio
import json

from asec.cli import build_parser
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_teams import (
    complete_worker_team,
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_parent_review,
    create_worker_team_tasks,
)
from tests.worker.test_workers import create_ready_task_with_context


_create_worker_team_parent_review_async = create_worker_team_parent_review


def create_worker_team_parent_review(*args, **kwargs):
    return asyncio.run(_create_worker_team_parent_review_async(*args, **kwargs))


def test_worker_team_cli_shows_lists_and_completes_task(conn, config, capsys):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    team_id = create_worker_team(
        conn,
        config,
        task_id=task_id,
        metadata={"source": "cli-test"},
    )
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Slice one",
                goal="Do the first slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["slice one done"],
            )
        ],
    )
    conn.commit()
    parser = build_parser()

    args = parser.parse_args(["--root", str(config.root), "debug", "worker", "team", "show", team_id])
    args.func(args)
    team_output = json.loads(capsys.readouterr().out)
    assert team_output["id"] == team_id
    assert team_output["metadata"] == {"source": "cli-test"}

    args = parser.parse_args(["--root", str(config.root), "debug", "worker", "team", "list", "--project-id", project_id])
    args.func(args)
    list_output = json.loads(capsys.readouterr().out)
    assert [item["id"] for item in list_output] == [team_id]

    args = parser.parse_args(["--root", str(config.root), "debug", "worker", "team", "tasks", team_id])
    args.func(args)
    tasks_output = json.loads(capsys.readouterr().out)
    assert [item["id"] for item in tasks_output] == team_task_ids
    assert tasks_output[0]["status"] == "pending"

    args = parser.parse_args(["--root", str(config.root), "debug", "worker", "team", "task", "show", team_task_ids[0]])
    args.func(args)
    task_output = json.loads(capsys.readouterr().out)
    assert task_output["id"] == team_task_ids[0]
    assert task_output["title"] == "Slice one"

    args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "worker",
            "team",
            "task",
            "complete",
            team_task_ids[0],
            "--status",
            "blocked",
            "--blocker",
            "needs larger scope",
        ]
    )
    args.func(args)
    assert capsys.readouterr().out.strip() == f"{team_task_ids[0]} -> blocked"

    args = parser.parse_args(["--root", str(config.root), "debug", "worker", "team", "tasks", team_id, "--status", "blocked"])
    args.func(args)
    blocked_output = json.loads(capsys.readouterr().out)
    assert [item["id"] for item in blocked_output] == team_task_ids
    assert blocked_output[0]["blocker"] == "needs larger scope"


def test_worker_team_cli_applies_parent_review_retry(conn, config, capsys):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Failed slice",
                goal="Retry this slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["slice retried"],
            )
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="failed",
        blocker="needs retry",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    conn.commit()
    parser = build_parser()

    args = parser.parse_args(
        ["--root", str(config.root), "debug", "worker", "team", "review", "apply", team_id, "--decision", "retry_all"]
    )
    args.func(args)

    assert capsys.readouterr().out.strip() == f"{team_id} -> retry_all"
    args = parser.parse_args(["--root", str(config.root), "debug", "worker", "team", "show", team_id])
    args.func(args)
    team_output = json.loads(capsys.readouterr().out)
    assert team_output["status"] == "planning"
    assert team_output["metadata"]["last_parent_review_decision"]["decision"] == "retry_all"
    assert team_output["metadata"]["pending_replan"]["retry_internal_task_ids"] == team_task_ids
    args = parser.parse_args(["--root", str(config.root), "debug", "worker", "team", "tasks", team_id])
    args.func(args)
    tasks_output = json.loads(capsys.readouterr().out)
    assert tasks_output[0]["status"] == "failed"
    assert tasks_output[0]["blocker"] == "needs retry"


def test_worker_team_cli_lists_and_shows_parent_reviews(conn, config, capsys):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Failed slice",
                goal="Retry this slice.",
                owned_paths=["pkg"],
                acceptance_criteria=["slice retried"],
            )
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=team_task_ids[0],
        status="failed",
        blocker="needs retry",
    )
    complete_worker_team(conn, config, worker_team_id=team_id, status="failed")
    create_worker_team_parent_review(conn, config, worker_team_id=team_id)
    conn.commit()
    parser = build_parser()

    args = parser.parse_args(["--root", str(config.root), "debug", "worker", "team", "review", "show", team_id])
    args.func(args)
    shown = json.loads(capsys.readouterr().out)
    assert shown["worker_team_id"] == team_id
    assert shown["pending_review"] is True
    assert shown["recommended_action"] == "retry_all"
    assert shown["retry_internal_task_ids"] == team_task_ids
    assert shown["last_decision"] is None

    args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
            "worker",
            "team",
            "review",
            "list",
            "--project-id",
            project_id,
            "--decision",
            "retry_all",
            "--pending-only",
        ]
    )
    args.func(args)
    listed = json.loads(capsys.readouterr().out)
    assert [item["worker_team_id"] for item in listed] == [team_id]

    args = parser.parse_args(
        ["--root", str(config.root), "debug", "worker", "team", "review", "apply", team_id, "--decision", "retry_all"]
    )
    args.func(args)
    capsys.readouterr()

    args = parser.parse_args(["--root", str(config.root), "debug", "worker", "team", "review", "show", team_id])
    args.func(args)
    applied = json.loads(capsys.readouterr().out)
    assert applied["pending_review"] is False
    assert applied["last_decision"] == "retry_all"
