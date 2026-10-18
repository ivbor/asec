from __future__ import annotations

import argparse
import asyncio
import json

from .worker_handlers import (
    cmd_worker_team_list as _cmd_worker_team_list,
    cmd_worker_team_show as _cmd_worker_team_show,
    cmd_worker_team_task_show as _cmd_worker_team_task_show,
    cmd_worker_team_tasks as _cmd_worker_team_tasks,
    register_worker_team_inspection_commands,
)
from ...storage.db import transaction
from ...control_plane.reviews import apply_worker_team_review_decision
from ...worker.worker_teams import (
    complete_worker_team_task,
    get_worker_team_parent_review_summary,
    list_worker_team_parent_review_summaries,
)
from .context import conn_from_args


def register_worker_team_commands(worker_sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    worker_team = worker_sub.add_parser("team")
    worker_team_sub = worker_team.add_subparsers()
    worker_team_task_sub = register_worker_team_inspection_commands(
        worker_team_sub,
        show_handler=cmd_worker_team_show,
        list_handler=cmd_worker_team_list,
        tasks_handler=cmd_worker_team_tasks,
        task_show_handler=cmd_worker_team_task_show,
    )
    worker_team_review = worker_team_sub.add_parser("review")
    worker_team_review_sub = worker_team_review.add_subparsers()
    worker_team_review_show = worker_team_review_sub.add_parser("show")
    worker_team_review_show.add_argument("worker_team_id")
    worker_team_review_show.set_defaults(func=cmd_worker_team_review_show)
    worker_team_review_list = worker_team_review_sub.add_parser("list")
    worker_team_review_list.add_argument("--project-id")
    worker_team_review_list.add_argument("--task-id")
    worker_team_review_list.add_argument("--status")
    worker_team_review_list.add_argument("--decision", choices=["accept", "retry_some", "retry_all"])
    worker_team_review_list.add_argument("--pending-only", action="store_true")
    worker_team_review_list.set_defaults(func=cmd_worker_team_review_list)
    worker_team_review_apply = worker_team_review_sub.add_parser("apply")
    worker_team_review_apply.add_argument("worker_team_id")
    worker_team_review_apply.add_argument("--decision", choices=["accept", "retry_some", "retry_all"])
    worker_team_review_apply.add_argument("--actor", default="operator")
    worker_team_review_apply.set_defaults(func=cmd_worker_team_review_apply)
    worker_team_task_complete = worker_team_task_sub.add_parser("complete")
    worker_team_task_complete.add_argument("worker_team_task_id")
    worker_team_task_complete.add_argument("--status", required=True)
    worker_team_task_complete.add_argument("--worker-subloop-id")
    worker_team_task_complete.add_argument("--result-ref")
    worker_team_task_complete.add_argument("--blocker")
    worker_team_task_complete.add_argument("--actor", default="team_lead")
    worker_team_task_complete.set_defaults(func=cmd_worker_team_task_complete)


def cmd_worker_team_show(args: argparse.Namespace) -> None:
    _cmd_worker_team_show(args, conn_factory=conn_from_args)


def cmd_worker_team_list(args: argparse.Namespace) -> None:
    _cmd_worker_team_list(args, conn_factory=conn_from_args)


def cmd_worker_team_tasks(args: argparse.Namespace) -> None:
    _cmd_worker_team_tasks(args, conn_factory=conn_from_args)


def cmd_worker_team_task_show(args: argparse.Namespace) -> None:
    _cmd_worker_team_task_show(args, conn_factory=conn_from_args)


def cmd_worker_team_review_apply(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = asyncio.run(apply_worker_team_review_decision(
            conn,
            config,
            worker_team_id=args.worker_team_id,
            decision=args.decision,
            actor=args.actor,
        ))
    print(f"{args.worker_team_id} -> {result['decision']}")


def cmd_worker_team_review_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(get_worker_team_parent_review_summary(conn, args.worker_team_id), indent=2, sort_keys=True))


def cmd_worker_team_review_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(
            json.dumps(
                list_worker_team_parent_review_summaries(
                    conn,
                    project_id=args.project_id,
                    task_id=args.task_id,
                    status=args.status,
                    decision=args.decision,
                    pending_only=args.pending_only,
                ),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_worker_team_task_complete(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        complete_worker_team_task(
            conn,
            config,
            worker_team_task_id=args.worker_team_task_id,
            status=args.status,
            worker_subloop_id=args.worker_subloop_id,
            result_ref=args.result_ref,
            blocker=args.blocker,
            actor=args.actor,
        )
    print(f"{args.worker_team_task_id} -> {args.status}")
