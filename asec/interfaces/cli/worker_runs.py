from __future__ import annotations

import argparse
import json

from .worker_handlers import (
    cmd_worker_run_list as _cmd_worker_run_list,
    cmd_worker_run_show as _cmd_worker_run_show,
    register_worker_run_inspection_commands,
)
from ...storage.db import transaction
from ...model_clients.codex_cli import CodexCliClient
from ...control_plane.reviews import apply_worker_run_decision
from ...worker.models import WorkerResultCreate, WorkerRunCreate
from ...worker.worker_execution import execute_worker_task_async
from ...worker.workers import (
    create_follow_up_task_candidate_from_worker_blocker,
    create_worker_run,
    submit_worker_result,
)
from .arguments import add_metadata_argument, parse_optional_json
from .context import conn_from_args
from .worker_execution_args import (
    add_worker_model_execution_arguments,
    validate_model_sandbox_with_isolation,
)


def register_worker_run_commands(worker_sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    worker_run = worker_sub.add_parser("run")
    worker_run_sub = worker_run.add_subparsers()
    worker_run_create = worker_run_sub.add_parser("create")
    worker_run_create.add_argument("--task-id", required=True)
    worker_run_create.add_argument("--plan")
    worker_run_create.add_argument("--started-by", default="operator")
    add_metadata_argument(worker_run_create)
    worker_run_create.add_argument("--actor", default="operator")
    worker_run_create.set_defaults(func=cmd_worker_run_create)
    worker_run_execute = worker_run_sub.add_parser("execute")
    worker_run_execute.add_argument("--task-id", required=True)
    worker_run_execute.add_argument("--plan")
    worker_run_execute.add_argument("--started-by", default="worker")
    add_metadata_argument(worker_run_execute)
    worker_run_execute.add_argument("--actor", default="worker")
    add_worker_model_execution_arguments(worker_run_execute, worktree_isolation_flag="enable")
    worker_run_execute.set_defaults(func=cmd_worker_run_execute)
    register_worker_run_inspection_commands(
        worker_run_sub,
        show_handler=cmd_worker_run_show,
        list_handler=cmd_worker_run_list,
    )
    worker_run_decide = worker_run_sub.add_parser("decide")
    worker_run_decide.add_argument("worker_run_id")
    worker_run_decide.add_argument("--decision", required=True, choices=["accept", "request_changes", "reject"])
    worker_run_decide.add_argument("--actor", default="operator")
    worker_run_decide.add_argument("--reason")
    worker_run_decide.set_defaults(func=cmd_worker_run_decide)

    worker_result = worker_sub.add_parser("result")
    worker_result_sub = worker_result.add_subparsers()
    worker_result_submit = worker_result_sub.add_parser("submit")
    worker_result_submit.add_argument("--worker-run-id", required=True)
    worker_result_submit.add_argument("--changed-file", action="append", default=[])
    worker_result_submit.add_argument("--tool-request-id", action="append", default=[])
    worker_result_submit.add_argument("--test-run", action="append", default=[])
    worker_result_submit.add_argument("--test-status", default="not_run")
    worker_result_submit.add_argument("--failure", action="append", default=[])
    worker_result_submit.add_argument("--acceptance-coverage", action="append", default=[])
    worker_result_submit.add_argument("--notes")
    worker_result_submit.add_argument("--blocker-report")
    worker_result_submit.add_argument("--actor", default="worker")
    worker_result_submit.set_defaults(func=cmd_worker_result_submit)

    worker_blocker = worker_sub.add_parser("blocker")
    worker_blocker_sub = worker_blocker.add_subparsers()
    worker_blocker_propose = worker_blocker_sub.add_parser("propose-follow-up")
    worker_blocker_propose.add_argument("--worker-run-id", required=True)
    worker_blocker_propose.add_argument("--sprint-plan-id", required=True)
    worker_blocker_propose.add_argument("--actor", default="engineering_lead")
    worker_blocker_propose.set_defaults(func=cmd_worker_blocker_propose_follow_up)


def cmd_worker_run_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        run_id = create_worker_run(
            conn,
            config,
            WorkerRunCreate(
                task_id=args.task_id,
                plan=parse_optional_json(args.plan),
                started_by=args.started_by,
                metadata=json.loads(args.metadata),
            ),
            actor=args.actor,
        )
    print(run_id)


async def cmd_worker_run_execute(args: argparse.Namespace) -> None:
    validate_model_sandbox_with_isolation(
        execute_model=True,
        enforce_tool_loop=not args.allow_direct_edits,
        model_sandbox=args.sandbox,
        isolate_worktrees=args.worktree_isolation,
        command_name="worker run execute",
    )
    config, conn = conn_from_args(args)
    with conn:
        result = await execute_worker_task_async(
            conn,
            config,
            task_id=args.task_id,
            client=CodexCliClient(
                model=args.model,
                sandbox=args.sandbox,
                timeout_seconds=args.model_timeout_seconds,
            ),
            plan=parse_optional_json(args.plan),
            actor=args.actor,
            started_by=args.started_by,
            metadata=json.loads(args.metadata),
            isolate_worktree=args.worktree_isolation,
            worktree_base_ref=args.worktree_base_ref,
            enforce_tool_loop=not args.allow_direct_edits,
            max_tool_rounds=args.max_tool_rounds,
        )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def cmd_worker_run_show(args: argparse.Namespace) -> None:
    _cmd_worker_run_show(args, conn_factory=conn_from_args)


def cmd_worker_run_list(args: argparse.Namespace) -> None:
    _cmd_worker_run_list(args, conn_factory=conn_from_args)


def cmd_worker_run_decide(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = apply_worker_run_decision(
            conn,
            config,
            worker_run_id=args.worker_run_id,
            decision=args.decision,
            actor=args.actor,
            reason=args.reason,
        )
    print(result["approval_id"])


def cmd_worker_result_submit(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result_ref = submit_worker_result(
            conn,
            config,
            WorkerResultCreate(
                worker_run_id=args.worker_run_id,
                changed_files=args.changed_file,
                tool_request_ids=args.tool_request_id,
                tests_run=args.test_run,
                test_status=args.test_status,
                failures=args.failure,
                acceptance_criteria_coverage=args.acceptance_coverage,
                notes=args.notes,
                blocker_report=parse_optional_json(args.blocker_report),
            ),
            actor=args.actor,
        )
    print(result_ref)


def cmd_worker_blocker_propose_follow_up(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        candidate_id = create_follow_up_task_candidate_from_worker_blocker(
            conn,
            config,
            worker_run_id=args.worker_run_id,
            sprint_plan_id=args.sprint_plan_id,
            actor=args.actor,
        )
    print(candidate_id)
