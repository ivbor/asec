from __future__ import annotations

import argparse
import json

from ...worker.path_expansions import get_path_expansion_request, list_path_expansion_requests, revoke_path_expansion_request
from .context import conn_from_args


def register_worker_path_expansion_commands(
    worker_sub: argparse._SubParsersAction[argparse.ArgumentParser],
) -> None:
    worker_path_expansion = worker_sub.add_parser("path-expansion")
    worker_path_expansion_sub = worker_path_expansion.add_subparsers()
    worker_path_expansion_show = worker_path_expansion_sub.add_parser("show")
    worker_path_expansion_show.add_argument("path_expansion_request_id")
    worker_path_expansion_show.set_defaults(func=cmd_worker_path_expansion_show)
    worker_path_expansion_list = worker_path_expansion_sub.add_parser("list")
    worker_path_expansion_list.add_argument("--project-id")
    worker_path_expansion_list.add_argument("--task-id")
    worker_path_expansion_list.add_argument("--worker-run-id")
    worker_path_expansion_list.add_argument("--status")
    worker_path_expansion_list.set_defaults(func=cmd_worker_path_expansion_list)
    worker_path_expansion_revoke = worker_path_expansion_sub.add_parser("revoke")
    worker_path_expansion_revoke.add_argument("path_expansion_request_id")
    worker_path_expansion_revoke.add_argument("--reason", default="manual operator revocation")
    worker_path_expansion_revoke.add_argument("--actor", default="operator")
    worker_path_expansion_revoke.set_defaults(func=cmd_worker_path_expansion_revoke)


def cmd_worker_path_expansion_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(get_path_expansion_request(conn, args.path_expansion_request_id), indent=2, sort_keys=True))


def cmd_worker_path_expansion_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(
            json.dumps(
                list_path_expansion_requests(
                    conn,
                    project_id=args.project_id,
                    task_id=args.task_id,
                    worker_run_id=args.worker_run_id,
                    status=args.status,
                ),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_worker_path_expansion_revoke(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn:
        reviewed = revoke_path_expansion_request(
            conn,
            config,
            args.path_expansion_request_id,
            actor=args.actor,
            reason=args.reason,
        )
        print(f"{reviewed['id']} -> {reviewed['status']}")
