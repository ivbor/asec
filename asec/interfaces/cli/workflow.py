from __future__ import annotations

import argparse
import json
from typing import Any

from ...storage.db import transaction
from asec.control.models import ProjectCreate, TaskCreate
from asec.planning.models import RequirementsUpdate
from ...control.projects import create_project, list_projects
from ...planning.requirements import (
    approve_requirements,
    check_completeness,
    get_requirements,
    reject_requirements,
    summarize_requirements,
    update_requirements,
)
from ...planning.requirements_history import list_requirements_history
from ...control_plane.tasks import transition_task_status
from ...control.tasks import create_task, get_task, replace_task_owned_paths
from .context import conn_from_args


def register_workflow_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    project = sub.add_parser("project")
    project_sub = project.add_subparsers()
    project_create = project_sub.add_parser("create")
    project_create.add_argument("--name", required=True)
    project_create.add_argument("--description", required=True)
    project_create.add_argument("--repo-path", default=".")
    project_create.add_argument("--owner", default="operator")
    project_create.add_argument(
        "--project-kind",
        choices=["implementation", "product_validation"],
        default="implementation",
    )
    project_create.set_defaults(func=cmd_project_create)
    project_list = project_sub.add_parser("list")
    project_list.set_defaults(func=cmd_project_list)

    task = sub.add_parser("task")
    task_sub = task.add_subparsers()
    task_create = task_sub.add_parser("create")
    task_create.add_argument("--project-id", required=True)
    task_create.add_argument("--title", required=True)
    task_create.add_argument("--goal", required=True)
    task_create.add_argument("--owner-role", required=True)
    task_create.add_argument("--owned-path", action="append", required=True)
    task_create.add_argument("--acceptance", action="append", required=True)
    task_create.add_argument("--required-capability", action="append", default=[])
    task_create.add_argument("--test", action="append", default=[])
    task_create.set_defaults(func=cmd_task_create)
    task_show = task_sub.add_parser("show")
    task_show.add_argument("task_id")
    task_show.set_defaults(func=cmd_task_show)
    task_transition = task_sub.add_parser("transition")
    task_transition.add_argument("task_id")
    task_transition.add_argument("status")
    task_transition.set_defaults(func=cmd_task_transition)
    task_scope = task_sub.add_parser("replace-scope")
    task_scope.add_argument("task_id")
    task_scope.add_argument("--owned-path", action="append", required=True)
    task_scope.add_argument("--actor", default="operator")
    task_scope.set_defaults(func=cmd_task_replace_scope)

    requirements = sub.add_parser("requirements")
    requirements_sub = requirements.add_subparsers()
    requirements_show = requirements_sub.add_parser("show")
    requirements_show.add_argument("--project-id", required=True)
    requirements_show.set_defaults(func=cmd_requirements_show)
    requirements_update = requirements_sub.add_parser("update")
    requirements_update.add_argument("--project-id", required=True)
    requirements_update.add_argument("--target-user", action="append", default=[])
    requirements_update.add_argument("--workflow", action="append", default=[])
    requirements_update.add_argument("--data", action="append", default=[])
    requirements_update.add_argument("--integration", action="append", default=[])
    requirements_update.add_argument("--requirement", action="append", default=[])
    requirements_update.add_argument("--assumption", action="append", default=[])
    requirements_update.add_argument("--open-question", action="append", default=[])
    requirements_update.add_argument("--acceptance", action="append", default=[])
    requirements_update.add_argument("--nfr", action="append", default=[])
    requirements_update.add_argument("--out-of-scope", action="append", default=[])
    requirements_update.set_defaults(func=cmd_requirements_update)
    requirements_check = requirements_sub.add_parser("check")
    requirements_check.add_argument("--project-id", required=True)
    requirements_check.set_defaults(func=cmd_requirements_check)
    requirements_summary = requirements_sub.add_parser("summarize")
    requirements_summary.add_argument("--project-id", required=True)
    requirements_summary.set_defaults(func=cmd_requirements_summarize)
    requirements_approve = requirements_sub.add_parser("approve")
    requirements_approve.add_argument("--project-id", required=True)
    requirements_approve.set_defaults(func=cmd_requirements_approve)
    requirements_reject = requirements_sub.add_parser("reject")
    requirements_reject.add_argument("--project-id", required=True)
    requirements_reject.set_defaults(func=cmd_requirements_reject)
    requirements_history = requirements_sub.add_parser("history")
    requirements_history.add_argument("--project-id", required=True)
    requirements_history.set_defaults(func=cmd_requirements_history)


def cmd_project_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        project_id = create_project(
            conn,
            config,
            ProjectCreate(args.name, args.description, args.repo_path, args.owner, args.project_kind),
        )
    print(project_id)


def cmd_project_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(list_projects(conn))


def cmd_task_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        task_id = create_task(
            conn,
            config,
            TaskCreate(
                project_id=args.project_id,
                title=args.title,
                goal=args.goal,
                owner_role=args.owner_role,
                owned_paths=args.owned_path,
                acceptance_criteria=args.acceptance,
                required_capabilities=args.required_capability,
                test_expectations=args.test,
            ),
        )
    print(task_id)


def cmd_task_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_row(get_task(conn, args.task_id))


def cmd_task_transition(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = transition_task_status(conn, config, task_id=args.task_id, status=args.status)
    print(f"{result['task_id']} -> {result['to']}")


def cmd_task_replace_scope(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        replace_task_owned_paths(
            conn,
            config,
            task_id=args.task_id,
            owned_paths=args.owned_path,
            actor=args.actor,
        )
    print(args.task_id)


def cmd_requirements_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_row(get_requirements(conn, args.project_id))


def cmd_requirements_update(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        update_requirements(
            conn,
            config,
            RequirementsUpdate(
                project_id=args.project_id,
                target_users=args.target_user,
                core_workflows=args.workflow,
                data_model_expectations=args.data,
                integrations=args.integration,
                confirmed_requirements=args.requirement,
                assumptions=args.assumption,
                open_questions=args.open_question,
                acceptance_criteria=args.acceptance,
                non_functional_requirements=args.nfr,
                out_of_scope=args.out_of_scope,
            ),
        )
    print(f"updated requirements for {args.project_id}")


def cmd_requirements_check(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(check_completeness(conn, args.project_id), indent=2, sort_keys=True))


def cmd_requirements_summarize(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        summary = summarize_requirements(conn, config, args.project_id)
    print(summary)


def cmd_requirements_approve(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        approve_requirements(conn, config, args.project_id)
    print(f"approved requirements for {args.project_id}")


def cmd_requirements_reject(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        reject_requirements(conn, config, args.project_id)
    print(f"rejected requirements for {args.project_id}")


def cmd_requirements_history(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(list_requirements_history(conn, args.project_id))


def _print_rows(rows: list[Any]) -> None:
    for row in rows:
        _print_row(row)


def _print_row(row: Any) -> None:
    if hasattr(row, "keys"):
        print(json.dumps({key: row[key] for key in row.keys()}, indent=2, sort_keys=True))
    else:
        print(row)
