from __future__ import annotations

import argparse
import json

from ...control_plane.unblock import (
    abandon_async_dispatch,
    apply_safe_worker_review,
    apply_worker_team_review,
    recover_async_dispatch,
    retry_async_dispatch,
)
from ...control_plane.work_queue import get_work_queue
from ...storage.db import transaction
from .context import conn_from_args


def register_control_plane_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    queue = sub.add_parser("queue")
    queue_sub = queue.add_subparsers()
    queue_show = queue_sub.add_parser("show")
    queue_show.add_argument("--project-id")
    queue_show.add_argument("--limit", type=int, default=50)
    queue_show.set_defaults(func=cmd_queue_show)
    unblock = sub.add_parser("unblock")
    unblock_sub = unblock.add_subparsers()
    async_job = unblock_sub.add_parser("async-job")
    async_job_sub = async_job.add_subparsers()
    async_job_retry = async_job_sub.add_parser("retry")
    async_job_retry.add_argument("job_id")
    async_job_retry.add_argument("--actor", default="operator")
    async_job_retry.set_defaults(func=cmd_unblock_async_job_retry)
    async_job_abandon = async_job_sub.add_parser("abandon")
    async_job_abandon.add_argument("job_id")
    async_job_abandon.add_argument("--reason", required=True)
    async_job_abandon.add_argument("--actor", default="operator")
    async_job_abandon.set_defaults(func=cmd_unblock_async_job_abandon)
    async_job_recover = async_job_sub.add_parser("recover")
    async_job_recover.add_argument("job_id")
    async_job_recover.add_argument("--reason", required=True)
    async_job_recover.add_argument("--actor", default="operator")
    async_job_recover.set_defaults(func=cmd_unblock_async_job_recover)

    worker_run = unblock_sub.add_parser("worker-run")
    worker_run_sub = worker_run.add_subparsers()
    worker_run_safe_decide = worker_run_sub.add_parser("safe-decide")
    worker_run_safe_decide.add_argument("worker_run_id")
    worker_run_safe_decide.add_argument("--actor", default="autonomy")
    worker_run_safe_decide.set_defaults(func=cmd_unblock_worker_run_safe_decide)

    worker_team = unblock_sub.add_parser("worker-team")
    worker_team_sub = worker_team.add_subparsers()
    worker_team_apply_review = worker_team_sub.add_parser("apply-review")
    worker_team_apply_review.add_argument("worker_team_id")
    worker_team_apply_review.add_argument("--decision", choices=["accept", "retry_some", "retry_all"])
    worker_team_apply_review.add_argument("--actor", default="operator")
    worker_team_apply_review.set_defaults(func=cmd_unblock_worker_team_apply_review)


def cmd_queue_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        queue = get_work_queue(conn, project_id=args.project_id, limit=args.limit)
    print(json.dumps(queue, indent=2, sort_keys=True))


def cmd_unblock_async_job_retry(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = retry_async_dispatch(conn, config, job_id=args.job_id, actor=args.actor)
    print(json.dumps(result, indent=2, sort_keys=True))


def cmd_unblock_async_job_abandon(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = abandon_async_dispatch(conn, config, job_id=args.job_id, reason=args.reason, actor=args.actor)
    print(json.dumps(result, indent=2, sort_keys=True))


def cmd_unblock_async_job_recover(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = recover_async_dispatch(conn, config, job_id=args.job_id, reason=args.reason, actor=args.actor)
    print(json.dumps(result, indent=2, sort_keys=True))


def cmd_unblock_worker_run_safe_decide(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = apply_safe_worker_review(conn, config, worker_run_id=args.worker_run_id, actor=args.actor)
    print(json.dumps(result, indent=2, sort_keys=True))


def cmd_unblock_worker_team_apply_review(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = apply_worker_team_review(
            conn,
            config,
            worker_team_id=args.worker_team_id,
            decision=args.decision,
            actor=args.actor,
        )
    print(json.dumps(result, indent=2, sort_keys=True))
