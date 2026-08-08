from __future__ import annotations

import argparse
import json
from collections.abc import Callable
from typing import Any

from ...storage.db import transaction
from ...worker.models import WorkerReviewCreate
from ...worker.worker_subloops import get_worker_subloop, list_worker_attempts, list_worker_subloops
from ...worker.worker_teams import get_worker_team, get_worker_team_task, list_worker_team_tasks, list_worker_teams
from ...worker.workers import create_worker_review, get_worker_run, list_worker_reviews, list_worker_runs

ConnFactory = Callable[[argparse.Namespace], tuple[Any, Any]]
Handler = Callable[[argparse.Namespace], None]


def register_worker_review_commands(
    worker_sub: Any,
    *,
    create_handler: Handler,
    list_handler: Handler,
) -> None:
    worker_review = worker_sub.add_parser("review")
    worker_review_sub = worker_review.add_subparsers()
    worker_review_create = worker_review_sub.add_parser("create")
    worker_review_create.add_argument("--worker-run-id", required=True)
    worker_review_create.add_argument("--verdict", required=True)
    worker_review_create.add_argument("--finding", action="append", default=[])
    worker_review_create.add_argument("--required-change", action="append", default=[])
    worker_review_create.add_argument("--test-reviewed", action="append", default=[])
    worker_review_create.add_argument("--architecture-alignment")
    worker_review_create.add_argument("--reviewer-role", default="engineering_lead")
    worker_review_create.add_argument("--actor", default="engineering_lead")
    worker_review_create.set_defaults(func=create_handler)
    worker_review_list = worker_review_sub.add_parser("list")
    worker_review_list.add_argument("--worker-run-id")
    worker_review_list.add_argument("--task-id")
    worker_review_list.set_defaults(func=list_handler)


def register_worker_run_inspection_commands(
    worker_run_sub: Any,
    *,
    show_handler: Handler,
    list_handler: Handler,
) -> None:
    worker_run_show = worker_run_sub.add_parser("show")
    worker_run_show.add_argument("worker_run_id")
    worker_run_show.set_defaults(func=show_handler)
    worker_run_list = worker_run_sub.add_parser("list")
    worker_run_list.add_argument("--task-id")
    worker_run_list.add_argument("--project-id")
    worker_run_list.add_argument("--status")
    worker_run_list.set_defaults(func=list_handler)


def register_worker_subloop_inspection_commands(
    worker_subloop_sub: Any,
    *,
    show_handler: Handler,
    list_handler: Handler,
    attempts_handler: Handler,
) -> None:
    worker_subloop_show = worker_subloop_sub.add_parser("show")
    worker_subloop_show.add_argument("worker_subloop_id")
    worker_subloop_show.set_defaults(func=show_handler)
    worker_subloop_list = worker_subloop_sub.add_parser("list")
    worker_subloop_list.add_argument("--project-id")
    worker_subloop_list.add_argument("--task-id")
    worker_subloop_list.add_argument("--status")
    worker_subloop_list.set_defaults(func=list_handler)
    worker_subloop_attempts = worker_subloop_sub.add_parser("attempts")
    worker_subloop_attempts.add_argument("worker_subloop_id")
    worker_subloop_attempts.set_defaults(func=attempts_handler)


def register_worker_team_inspection_commands(
    worker_team_sub: Any,
    *,
    show_handler: Handler,
    list_handler: Handler,
    tasks_handler: Handler,
    task_show_handler: Handler,
) -> Any:
    worker_team_show = worker_team_sub.add_parser("show")
    worker_team_show.add_argument("worker_team_id")
    worker_team_show.set_defaults(func=show_handler)
    worker_team_list = worker_team_sub.add_parser("list")
    worker_team_list.add_argument("--project-id")
    worker_team_list.add_argument("--task-id")
    worker_team_list.add_argument("--status")
    worker_team_list.set_defaults(func=list_handler)
    worker_team_tasks = worker_team_sub.add_parser("tasks")
    worker_team_tasks.add_argument("worker_team_id")
    worker_team_tasks.add_argument("--status")
    worker_team_tasks.set_defaults(func=tasks_handler)
    worker_team_task = worker_team_sub.add_parser("task")
    worker_team_task_sub = worker_team_task.add_subparsers()
    worker_team_task_show = worker_team_task_sub.add_parser("show")
    worker_team_task_show.add_argument("worker_team_task_id")
    worker_team_task_show.set_defaults(func=task_show_handler)
    return worker_team_task_sub


def cmd_worker_run_show(args: argparse.Namespace, *, conn_factory: ConnFactory) -> None:
    _, conn = conn_factory(args)
    with conn:
        print(json.dumps(get_worker_run(conn, args.worker_run_id), indent=2, sort_keys=True))


def cmd_worker_run_list(args: argparse.Namespace, *, conn_factory: ConnFactory) -> None:
    _, conn = conn_factory(args)
    with conn:
        print(
            json.dumps(
                list_worker_runs(
                    conn,
                    task_id=args.task_id,
                    project_id=args.project_id,
                    status=args.status,
                ),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_worker_subloop_show(args: argparse.Namespace, *, conn_factory: ConnFactory) -> None:
    _, conn = conn_factory(args)
    with conn:
        print(json.dumps(get_worker_subloop(conn, args.worker_subloop_id), indent=2, sort_keys=True))


def cmd_worker_subloop_list(args: argparse.Namespace, *, conn_factory: ConnFactory) -> None:
    _, conn = conn_factory(args)
    with conn:
        print(
            json.dumps(
                list_worker_subloops(
                    conn,
                    project_id=args.project_id,
                    task_id=args.task_id,
                    status=args.status,
                ),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_worker_subloop_attempts(args: argparse.Namespace, *, conn_factory: ConnFactory) -> None:
    _, conn = conn_factory(args)
    with conn:
        print(json.dumps(list_worker_attempts(conn, args.worker_subloop_id), indent=2, sort_keys=True))


def cmd_worker_team_show(args: argparse.Namespace, *, conn_factory: ConnFactory) -> None:
    _, conn = conn_factory(args)
    with conn:
        print(json.dumps(get_worker_team(conn, args.worker_team_id), indent=2, sort_keys=True))


def cmd_worker_team_list(args: argparse.Namespace, *, conn_factory: ConnFactory) -> None:
    _, conn = conn_factory(args)
    with conn:
        print(
            json.dumps(
                list_worker_teams(
                    conn,
                    project_id=args.project_id,
                    task_id=args.task_id,
                    status=args.status,
                ),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_worker_team_tasks(args: argparse.Namespace, *, conn_factory: ConnFactory) -> None:
    _, conn = conn_factory(args)
    with conn:
        print(
            json.dumps(
                list_worker_team_tasks(
                    conn,
                    args.worker_team_id,
                    status=args.status,
                ),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_worker_team_task_show(args: argparse.Namespace, *, conn_factory: ConnFactory) -> None:
    _, conn = conn_factory(args)
    with conn:
        print(json.dumps(get_worker_team_task(conn, args.worker_team_task_id), indent=2, sort_keys=True))


def cmd_worker_review_create(args: argparse.Namespace, *, conn_factory: ConnFactory) -> None:
    config, conn = conn_factory(args)
    with conn, transaction(conn):
        review_id = create_worker_review(
            conn,
            config,
            WorkerReviewCreate(
                worker_run_id=args.worker_run_id,
                verdict=args.verdict,
                findings=args.finding,
                required_changes=args.required_change,
                tests_reviewed=args.test_reviewed,
                architecture_alignment=args.architecture_alignment,
                reviewer_role=args.reviewer_role,
            ),
            actor=args.actor,
        )
    print(review_id)


def cmd_worker_review_list(args: argparse.Namespace, *, conn_factory: ConnFactory) -> None:
    _, conn = conn_factory(args)
    with conn:
        print(
            json.dumps(
                list_worker_reviews(
                    conn,
                    worker_run_id=args.worker_run_id,
                    task_id=args.task_id,
                ),
                indent=2,
                sort_keys=True,
            )
        )
