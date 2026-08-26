from __future__ import annotations

import argparse
import json
from typing import Any

from ...planning.architecture import (
    approve_architecture_package,
    create_architecture_decision,
    create_architecture_package,
    get_architecture_decision,
    get_latest_architecture_package,
    get_architecture_package,
    list_architecture_decisions,
    list_architecture_packages,
    update_architecture_decision_status,
)
from ...planning.architecture_approval_flow import approve_architecture_for_sprint_planning
from ...planning.architecture_reviews import create_architecture_review, list_architecture_reviews
from ...storage.db import transaction
from asec.planning.models import ArchitectureDecisionCreate, ArchitecturePackageCreate, ArchitectureReviewCreate, TeamBoundaryCreate
from ...planning.team_boundaries import create_team_boundary, list_team_boundaries
from .context import conn_from_args


def register_architecture_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    architecture = sub.add_parser("architecture")
    architecture_sub = architecture.add_subparsers()
    architecture_package = architecture_sub.add_parser("package")
    architecture_package_sub = architecture_package.add_subparsers()
    architecture_package_create = architecture_package_sub.add_parser("create")
    architecture_package_create.add_argument("--project-id", required=True)
    architecture_package_create.add_argument("--summary", required=True)
    architecture_package_create.add_argument("--stack-direction", required=True)
    architecture_package_create.add_argument("--data-model-direction", required=True)
    architecture_package_create.add_argument("--api-boundary", action="append", required=True)
    architecture_package_create.add_argument("--testing-strategy", required=True)
    architecture_package_create.add_argument("--security-assumption", action="append", required=True)
    architecture_package_create.add_argument("--requirements-history-id")
    architecture_package_create.add_argument("--deployment-assumption", action="append", default=[])
    architecture_package_create.add_argument("--observability-assumption", action="append", default=[])
    architecture_package_create.add_argument("--integration", action="append", default=[])
    architecture_package_create.set_defaults(func=cmd_architecture_package_create)
    architecture_package_approve = architecture_package_sub.add_parser("approve")
    architecture_package_approve.add_argument("package_id")
    architecture_package_approve.add_argument("--actor", default="operator")
    architecture_package_approve.add_argument("--reason")
    architecture_package_approve.set_defaults(func=cmd_architecture_package_approve)
    architecture_package_request_revision = architecture_package_sub.add_parser("request-revision")
    architecture_package_request_revision.add_argument("package_id")
    architecture_package_request_revision.add_argument("--actor", default="operator")
    architecture_package_request_revision.add_argument("--reason")
    architecture_package_request_revision.set_defaults(func=cmd_architecture_package_request_revision)
    architecture_package_approve_for_sprint = architecture_package_sub.add_parser("approve-for-sprint")
    architecture_package_approve_for_sprint.add_argument("package_id")
    architecture_package_approve_for_sprint.add_argument("--actor", default="operator")
    architecture_package_approve_for_sprint.add_argument("--reason")
    architecture_package_approve_for_sprint.set_defaults(func=cmd_architecture_package_approve_for_sprint)

    architecture_adr = architecture_sub.add_parser("adr")
    architecture_adr_sub = architecture_adr.add_subparsers()
    architecture_adr_create = architecture_adr_sub.add_parser("create")
    architecture_adr_create.add_argument("--project-id", required=True)
    architecture_adr_create.add_argument("--title", required=True)
    architecture_adr_create.add_argument("--context", required=True)
    architecture_adr_create.add_argument("--decision", required=True)
    architecture_adr_create.add_argument("--consequence", required=True)
    architecture_adr_create.add_argument("--alternative", action="append", required=True)
    architecture_adr_create.add_argument("--owner", default="architect")
    architecture_adr_create.add_argument("--status", default="proposed")
    architecture_adr_create.add_argument("--supersedes")
    architecture_adr_create.set_defaults(func=cmd_architecture_adr_create)
    architecture_adr_status = architecture_adr_sub.add_parser("status")
    architecture_adr_status.add_argument("decision_id")
    architecture_adr_status.add_argument("status")
    architecture_adr_status.set_defaults(func=cmd_architecture_adr_status)

    architecture_review = architecture_sub.add_parser("review")
    architecture_review_sub = architecture_review.add_subparsers()
    architecture_review_create = architecture_review_sub.add_parser("create")
    architecture_review_create.add_argument("--package-id", required=True)
    architecture_review_create.add_argument("--reviewer-role", required=True)
    architecture_review_create.add_argument("--verdict", required=True)
    architecture_review_create.add_argument("--finding", action="append", default=[])
    architecture_review_create.add_argument("--required-change", action="append", default=[])
    architecture_review_create.add_argument("--risk", action="append", default=[])
    architecture_review_create.add_argument("--actor", default="operator")
    architecture_review_create.set_defaults(func=cmd_architecture_review_create)

    architecture_boundary = architecture_sub.add_parser("boundary")
    architecture_boundary_sub = architecture_boundary.add_subparsers()
    architecture_boundary_create = architecture_boundary_sub.add_parser("create")
    architecture_boundary_create.add_argument("--package-id", required=True)
    architecture_boundary_create.add_argument("--name", required=True)
    architecture_boundary_create.add_argument("--responsibility", action="append", required=True)
    architecture_boundary_create.add_argument("--owned-path", action="append", required=True)
    architecture_boundary_create.add_argument("--interface", action="append", required=True)
    architecture_boundary_create.add_argument("--dependency", action="append", default=[])
    architecture_boundary_create.add_argument("--risk", action="append", default=[])
    architecture_boundary_create.add_argument("--actor", default="operator")
    architecture_boundary_create.set_defaults(func=cmd_architecture_boundary_create)

    architecture_package_list = architecture_package_sub.add_parser("list")
    architecture_package_list.add_argument("--project-id")
    architecture_package_list.set_defaults(func=cmd_architecture_package_list)
    architecture_package_latest = architecture_package_sub.add_parser("latest")
    architecture_package_latest.add_argument("--project-id", required=True)
    architecture_package_latest.set_defaults(func=cmd_architecture_package_latest)
    architecture_package_show = architecture_package_sub.add_parser("show")
    architecture_package_show.add_argument("package_id")
    architecture_package_show.set_defaults(func=cmd_architecture_package_show)

    architecture_adr_list = architecture_adr_sub.add_parser("list")
    architecture_adr_list.add_argument("--project-id")
    architecture_adr_list.set_defaults(func=cmd_architecture_adr_list)
    architecture_adr_show = architecture_adr_sub.add_parser("show")
    architecture_adr_show.add_argument("decision_id")
    architecture_adr_show.set_defaults(func=cmd_architecture_adr_show)

    architecture_review_list = architecture_review_sub.add_parser("list")
    architecture_review_list.add_argument("--package-id", required=True)
    architecture_review_list.set_defaults(func=cmd_architecture_review_list)

    architecture_boundary_list = architecture_boundary_sub.add_parser("list")
    architecture_boundary_list.add_argument("--package-id", required=True)
    architecture_boundary_list.set_defaults(func=cmd_architecture_boundary_list)


def cmd_architecture_package_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        package_id = create_architecture_package(
            conn,
            config,
            ArchitecturePackageCreate(
                project_id=args.project_id,
                requirements_history_id=args.requirements_history_id,
                summary=args.summary,
                stack_direction=args.stack_direction,
                data_model_direction=args.data_model_direction,
                api_boundaries=args.api_boundary,
                testing_strategy=args.testing_strategy,
                deployment_assumptions=args.deployment_assumption,
                security_assumptions=args.security_assumption,
                observability_assumptions=args.observability_assumption,
                integration_list=args.integration,
            ),
        )
    print(package_id)


def cmd_architecture_package_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(list_architecture_packages(conn, args.project_id))


def cmd_architecture_package_latest(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_row(get_latest_architecture_package(conn, args.project_id))


def cmd_architecture_package_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_row(get_architecture_package(conn, args.package_id))


def cmd_architecture_package_approve(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        changed = approve_architecture_package(
            conn,
            config,
            args.package_id,
            actor=args.actor,
            reason=args.reason,
        )
    status = "approved" if changed else "already approved"
    print(f"{args.package_id} {status}")


def cmd_architecture_package_request_revision(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    from ...planning.architecture import request_architecture_revision

    with conn, transaction(conn):
        changed = request_architecture_revision(
            conn,
            config,
            args.package_id,
            actor=args.actor,
            reason=args.reason,
        )
    print(f"{args.package_id} {'revision requested' if changed else 'already marked for revision'}")


def cmd_architecture_package_approve_for_sprint(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        result = approve_architecture_for_sprint_planning(
            conn,
            config,
            args.package_id,
            actor=args.actor,
            reason=args.reason,
        )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))


def cmd_architecture_adr_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        decision_id = create_architecture_decision(
            conn,
            config,
            ArchitectureDecisionCreate(
                project_id=args.project_id,
                title=args.title,
                context=args.context,
                decision=args.decision,
                consequences=args.consequence,
                alternatives_considered=args.alternative,
                owner=args.owner,
                status=args.status,
                supersedes=args.supersedes,
            ),
        )
    print(decision_id)


def cmd_architecture_adr_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(list_architecture_decisions(conn, args.project_id))


def cmd_architecture_adr_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_row(get_architecture_decision(conn, args.decision_id))


def cmd_architecture_adr_status(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        changed = update_architecture_decision_status(conn, config, args.decision_id, args.status)
    status = args.status if changed else f"already {args.status}"
    print(f"{args.decision_id} {status}")


def cmd_architecture_review_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        review_id = create_architecture_review(
            conn,
            config,
            ArchitectureReviewCreate(
                architecture_package_id=args.package_id,
                reviewer_role=args.reviewer_role,
                verdict=args.verdict,
                findings=args.finding,
                required_changes=args.required_change,
                risks=args.risk,
            ),
            actor=args.actor,
        )
    print(review_id)


def cmd_architecture_review_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(list_architecture_reviews(conn, args.package_id))


def cmd_architecture_boundary_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        boundary_id = create_team_boundary(
            conn,
            config,
            TeamBoundaryCreate(
                architecture_package_id=args.package_id,
                name=args.name,
                responsibilities=args.responsibility,
                owned_paths=args.owned_path,
                interfaces=args.interface,
                dependencies=args.dependency,
                risks=args.risk,
            ),
            actor=args.actor,
        )
    print(boundary_id)


def cmd_architecture_boundary_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        _print_rows(list_team_boundaries(conn, args.package_id))


def _print_rows(rows: list[Any]) -> None:
    for row in rows:
        _print_row(row)


def _print_row(row: Any) -> None:
    if hasattr(row, "keys"):
        print(json.dumps({key: row[key] for key in row.keys()}, indent=2, sort_keys=True))
    else:
        print(row)
