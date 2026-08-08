from __future__ import annotations

import argparse

from .worker_handlers import (
    cmd_worker_team_list as _cmd_worker_team_list,
    cmd_worker_team_show as _cmd_worker_team_show,
    cmd_worker_team_task_show as _cmd_worker_team_task_show,
    cmd_worker_team_tasks as _cmd_worker_team_tasks,
    register_worker_team_inspection_commands,
)
from ...storage.db import transaction
from ...worker.worker_teams import complete_worker_team_task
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
