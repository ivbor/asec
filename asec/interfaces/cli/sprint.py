from __future__ import annotations

import argparse
import json
from typing import Any

from ...control.capability_reports import create_capability_check_report, get_capability_check_report
from ...storage.db import transaction
from asec.control.models import CapabilityCheckReportCreate
from asec.planning.models import SprintPlanCreate, SprintTaskCandidateCreate
from ...planning.sprint_plans import (
    approve_sprint_plan,
    create_sprint_plan,
    get_sprint_plan,
    list_sprint_plans,
    validate_sprint_approval_readiness,
)
from ...planning.sprint_approval_flow import approve_sprint_for_execution
from ...planning.sprint_tasks import (
    create_sprint_task_candidate,
    list_sprint_task_candidates,
    promote_sprint_task_candidates,
)
from .context import conn_from_args


def register_sprint_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    sprint = sub.add_parser("sprint")
    sprint_sub = sprint.add_subparsers()
    sprint_plan = sprint_sub.add_parser("plan")
    sprint_plan_sub = sprint_plan.add_subparsers()
    sprint_plan_create = sprint_plan_sub.add_parser("create")
    sprint_plan_create.add_argument("--project-id", required=True)
    sprint_plan_create.add_argument("--architecture-package-id", required=True)
    sprint_plan_create.add_argument("--architecture-revision-id", required=True)
    sprint_plan_create.add_argument("--number", type=int, required=True)
    sprint_plan_create.add_argument("--goal", required=True)
    sprint_plan_create.add_argument("--capacity-budget")
    sprint_plan_create.add_argument("--token-budget", type=int)
    sprint_plan_create.add_argument("--actor", default="operator")
    sprint_plan_create.set_defaults(func=cmd_sprint_plan_create)
    sprint_plan_approve = sprint_plan_sub.add_parser("approve")
    sprint_plan_approve.add_argument("plan_id")
    sprint_plan_approve.add_argument("--actor", default="operator")
    sprint_plan_approve.add_argument("--reason")
    sprint_plan_approve.set_defaults(func=cmd_sprint_plan_approve)
    sprint_plan_approve_for_execution = sprint_plan_sub.add_parser("approve-for-execution")
    sprint_plan_approve_for_execution.add_argument("plan_id")
    sprint_plan_approve_for_execution.add_argument("--actor", default="operator")
    sprint_plan_approve_for_execution.add_argument("--reason")
    sprint_plan_approve_for_execution.set_defaults(func=cmd_sprint_plan_approve_for_execution)

    sprint_task = sprint_sub.add_parser("task")
    sprint_task_sub = sprint_task.add_subparsers()
    sprint_task_add = sprint_task_sub.add_parser("add")
    sprint_task_add.add_argument("--sprint-plan-id", required=True)
    sprint_task_add.add_argument("--project-id", required=True)
    sprint_task_add.add_argument("--title", required=True)
    sprint_task_add.add_argument("--goal", required=True)
    sprint_task_add.add_argument("--owner-role", required=True)
    sprint_task_add.add_argument("--owned-path", action="append", required=True)
    sprint_task_add.add_argument("--acceptance", action="append", required=True)
    sprint_task_add.add_argument("--test", action="append", required=True)
    sprint_task_add.add_argument("--team-boundary-id")
    sprint_task_add.add_argument("--dependency", action="append", default=[])
    sprint_task_add.add_argument("--required-capability", action="append", default=[])
    sprint_task_add.add_argument("--risk", action="append", default=[])
    sprint_task_add.add_argument("--actor", default="operator")
    sprint_task_add.set_defaults(func=cmd_sprint_task_add)
    sprint_task_promote = sprint_task_sub.add_parser("promote")
    sprint_task_promote.add_argument("--sprint-plan-id", required=True)
    sprint_task_promote.add_argument("--actor", default="operator")
    sprint_task_promote.set_defaults(func=cmd_sprint_task_promote)
    sprint_plan_list = sprint_plan_sub.add_parser("list")
    sprint_plan_list.add_argument("--project-id")
    sprint_plan_list.add_argument("--architecture-package-id")
    sprint_plan_list.set_defaults(func=cmd_sprint_plan_list)
    sprint_plan_show = sprint_plan_sub.add_parser("show")
    sprint_plan_show.add_argument("plan_id")
    sprint_plan_show.set_defaults(func=cmd_sprint_plan_show)
    sprint_plan_readiness = sprint_plan_sub.add_parser("readiness")
    sprint_plan_readiness.add_argument("plan_id")
    sprint_plan_readiness.set_defaults(func=cmd_sprint_plan_readiness)

    sprint_task_list = sprint_task_sub.add_parser("list")
    sprint_task_list.add_argument("--sprint-plan-id")
    sprint_task_list.add_argument("--project-id")
    sprint_task_list.add_argument("--team-boundary-id")
    sprint_task_list.set_defaults(func=cmd_sprint_task_list)

    sprint_capability = sprint_sub.add_parser("capability-check")
    sprint_capability.add_argument("--sprint-plan-id", required=True)
    sprint_capability.add_argument("--waive", action="append", default=[])
    sprint_capability.add_argument("--actor", default="operator")
    sprint_capability.set_defaults(func=cmd_sprint_capability_check)


def cmd_sprint_plan_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        plan_id = create_sprint_plan(
            conn,
            config,
            SprintPlanCreate(
                project_id=args.project_id,
                architecture_package_id=args.architecture_package_id,
                architecture_revision_id=args.architecture_revision_id,
                number=args.number,
                goal=args.goal,
                capacity_budget=args.capacity_budget,
                token_budget=args.token_budget,
            ),
            actor=args.actor,
        )
    print(plan_id)


def cmd_sprint_plan_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(
            list_sprint_plans(
                conn,
                project_id=args.project_id,
                architecture_package_id=args.architecture_package_id,
            )
        )


def cmd_sprint_plan_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_row(get_sprint_plan(conn, args.plan_id))


def cmd_sprint_plan_readiness(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(validate_sprint_approval_readiness(conn, args.plan_id), indent=2, sort_keys=True))


def cmd_sprint_plan_approve(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        changed = approve_sprint_plan(conn, config, args.plan_id, actor=args.actor, reason=args.reason)
    status = "approved" if changed else "already approved"
    print(f"{args.plan_id} {status}")


def cmd_sprint_plan_approve_for_execution(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = approve_sprint_for_execution(
            conn,
            config,
            args.plan_id,
            actor=args.actor,
            reason=args.reason,
        )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def cmd_sprint_task_add(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        candidate_id = create_sprint_task_candidate(
            conn,
            config,
            SprintTaskCandidateCreate(
                sprint_plan_id=args.sprint_plan_id,
                project_id=args.project_id,
                title=args.title,
                goal=args.goal,
                owner_role=args.owner_role,
                owned_paths=args.owned_path,
                acceptance_criteria=args.acceptance,
                test_expectations=args.test,
                team_boundary_id=args.team_boundary_id,
                dependencies=args.dependency,
                required_capabilities=args.required_capability,
                risk_notes=args.risk,
            ),
            actor=args.actor,
        )
    print(candidate_id)


def cmd_sprint_task_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(
            list_sprint_task_candidates(
                conn,
                sprint_plan_id=args.sprint_plan_id,
                project_id=args.project_id,
                team_boundary_id=args.team_boundary_id,
            )
        )


def cmd_sprint_task_promote(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        task_ids = promote_sprint_task_candidates(conn, config, args.sprint_plan_id, actor=args.actor)
    print("\n".join(task_ids))


def cmd_sprint_capability_check(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        report_id = create_capability_check_report(
            conn,
            config,
            CapabilityCheckReportCreate(
                sprint_plan_id=args.sprint_plan_id,
                waived_capabilities=args.waive,
            ),
            actor=args.actor,
        )
        report = get_capability_check_report(conn, report_id)
    _print_row(report)


def _print_row(row: Any) -> None:
    if hasattr(row, "keys"):
        print(json.dumps({key: row[key] for key in row.keys()}, indent=2, sort_keys=True))
    else:
        print(row)


def _print_rows(rows: list[Any]) -> None:
    for row in rows:
        _print_row(row)
