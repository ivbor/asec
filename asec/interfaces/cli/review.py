from __future__ import annotations

import argparse
import json
from pathlib import Path

from ...storage.db import transaction
from ...model_clients.codex_cli import CodexCliClient
from ...review.failure_triage import (
    create_failure_report,
    create_failure_reports_for_merge_readiness,
    get_failure_report,
    list_failure_reports,
)
from ...review.merge_readiness import (
    create_deterministic_merge_readiness_check,
    get_merge_readiness_check,
    list_merge_readiness_checks,
)
from asec.review.models import FailureReportCreate, PostMergeValidationCreate
from ...review.post_merge import create_post_merge_validation, get_post_merge_validation, list_post_merge_validations
from ...review.product_validation import (
    ProductAcceptanceSuiteOptions,
    collect_product_scenario_run,
    run_product_acceptance_suite_async,
)
from ...review.reconciliation import create_reconciliation_proposal_from_failure_report
from .arguments import add_metadata_argument
from .context import conn_from_args


def register_review_commands(sub: argparse._SubParsersAction[argparse.ArgumentParser]) -> None:
    merge_readiness = sub.add_parser("merge-readiness")
    merge_readiness_sub = merge_readiness.add_subparsers()
    merge_readiness_create = merge_readiness_sub.add_parser("create")
    merge_readiness_create.add_argument("--worker-run-id", required=True)
    merge_readiness_create.add_argument("--engineering-review-id", required=True)
    merge_readiness_create.add_argument("--operator-decision-id", required=True)
    merge_readiness_create.add_argument("--conflict-path", action="append", default=[])
    merge_readiness_create.add_argument("--actor", default="engineering_lead")
    merge_readiness_create.set_defaults(func=cmd_merge_readiness_create)
    merge_readiness_show = merge_readiness_sub.add_parser("show")
    merge_readiness_show.add_argument("check_id")
    merge_readiness_show.set_defaults(func=cmd_merge_readiness_show)
    merge_readiness_list = merge_readiness_sub.add_parser("list")
    merge_readiness_list.add_argument("--worker-run-id")
    merge_readiness_list.add_argument("--task-id")
    merge_readiness_list.add_argument("--project-id")
    merge_readiness_list.add_argument("--status")
    merge_readiness_list.set_defaults(func=cmd_merge_readiness_list)

    failure = sub.add_parser("failure")
    failure_sub = failure.add_subparsers()
    failure_report = failure_sub.add_parser("report")
    failure_report_sub = failure_report.add_subparsers()
    failure_report_create = failure_report_sub.add_parser("create")
    failure_report_create.add_argument("--project-id", required=True)
    failure_report_create.add_argument("--task-id", required=True)
    failure_report_create.add_argument("--source-type", required=True)
    failure_report_create.add_argument("--failure-class", required=True)
    failure_report_create.add_argument("--severity", required=True)
    failure_report_create.add_argument("--summary", required=True)
    failure_report_create.add_argument("--recommended-action", required=True)
    failure_report_create.add_argument("--worker-run-id")
    failure_report_create.add_argument("--merge-readiness-check-id")
    failure_report_create.add_argument("--root-cause")
    failure_report_create.add_argument("--evidence-ref", action="append", default=[])
    failure_report_create.add_argument("--operator-attention", action="append", default=[])
    add_metadata_argument(failure_report_create)
    failure_report_create.add_argument("--status", default="open")
    failure_report_create.add_argument("--actor", default="engineering_lead")
    failure_report_create.set_defaults(func=cmd_failure_report_create)
    failure_report_triage = failure_report_sub.add_parser("triage")
    failure_report_triage.add_argument("--merge-readiness-check-id", required=True)
    failure_report_triage.add_argument("--actor", default="engineering_lead")
    failure_report_triage.set_defaults(func=cmd_failure_report_triage)
    failure_report_show = failure_report_sub.add_parser("show")
    failure_report_show.add_argument("report_id")
    failure_report_show.set_defaults(func=cmd_failure_report_show)
    failure_report_list = failure_report_sub.add_parser("list")
    failure_report_list.add_argument("--project-id")
    failure_report_list.add_argument("--task-id")
    failure_report_list.add_argument("--worker-run-id")
    failure_report_list.add_argument("--merge-readiness-check-id")
    failure_report_list.add_argument("--failure-class")
    failure_report_list.add_argument("--status")
    failure_report_list.set_defaults(func=cmd_failure_report_list)

    reconciliation = sub.add_parser("reconciliation")
    reconciliation_sub = reconciliation.add_subparsers()
    reconciliation_propose = reconciliation_sub.add_parser("propose")
    reconciliation_propose.add_argument("--failure-report-id", required=True)
    reconciliation_propose.add_argument("--sprint-plan-id", required=True)
    reconciliation_propose.add_argument("--actor", default="engineering_lead")
    reconciliation_propose.set_defaults(func=cmd_reconciliation_propose)

    post_merge = sub.add_parser("post-merge")
    post_merge_sub = post_merge.add_subparsers()
    post_merge_validation = post_merge_sub.add_parser("validation")
    post_merge_validation_sub = post_merge_validation.add_subparsers()
    post_merge_validation_create = post_merge_validation_sub.add_parser("create")
    post_merge_validation_create.add_argument("--merge-readiness-check-id", required=True)
    post_merge_validation_create.add_argument("--status", required=True)
    post_merge_validation_create.add_argument("--command-run", action="append", default=[])
    post_merge_validation_create.add_argument("--failure", action="append", default=[])
    post_merge_validation_create.add_argument("--artifact-ref", action="append", default=[])
    post_merge_validation_create.add_argument("--commit-ref")
    post_merge_validation_create.add_argument("--follow-up-recommendation")
    add_metadata_argument(post_merge_validation_create)
    post_merge_validation_create.add_argument("--actor", default="operator")
    post_merge_validation_create.set_defaults(func=cmd_post_merge_validation_create)
    post_merge_validation_show = post_merge_validation_sub.add_parser("show")
    post_merge_validation_show.add_argument("validation_id")
    post_merge_validation_show.set_defaults(func=cmd_post_merge_validation_show)
    post_merge_validation_list = post_merge_validation_sub.add_parser("list")
    post_merge_validation_list.add_argument("--project-id")
    post_merge_validation_list.add_argument("--task-id")
    post_merge_validation_list.add_argument("--worker-run-id")
    post_merge_validation_list.add_argument("--merge-readiness-check-id")
    post_merge_validation_list.add_argument("--status")
    post_merge_validation_list.set_defaults(func=cmd_post_merge_validation_list)

    product_validation = sub.add_parser("product-validation")
    product_validation_sub = product_validation.add_subparsers()
    product_validation_collect = product_validation_sub.add_parser("collect")
    product_validation_collect.add_argument("--project-id")
    product_validation_collect.set_defaults(func=cmd_product_validation_collect)
    product_validation_run = product_validation_sub.add_parser("run")
    product_validation_run.add_argument("--repo-path", required=True)
    product_validation_run.add_argument("--project-id")
    product_validation_run.add_argument("--owned-path", action="append")
    product_validation_run.add_argument("--actor", default="product_validator")
    product_validation_run.add_argument("--model-sandbox", default="danger-full-access")
    product_validation_run.add_argument("--model", help="Codex model ID to use for live Codex CLI invocations")
    product_validation_run.add_argument("--model-timeout-seconds", type=float, default=300)
    product_validation_run.add_argument("--max-edits", type=int, default=3)
    product_validation_run.add_argument("--allow-direct-edits", action="store_true")
    product_validation_run.add_argument(
        "--pm-answers-file",
        help="JSON object mapping PM interview questions to explicit client answers.",
    )
    product_validation_run.add_argument(
        "--approve-requirements",
        action="store_true",
        help="Approve requirements after all supplied PM questions are answered.",
    )
    product_validation_run.add_argument(
        "--execute-planning-models",
        action="store_true",
        help="Call architecture, engineering-lead, and sprint-planning models during the preflight tick.",
    )
    product_validation_run.add_argument(
        "--isolate-worktrees",
        action="store_true",
        help="Run workers in isolated worktrees instead of editing the supplied repository.",
    )
    product_validation_run.set_defaults(func=cmd_product_validation_run)


def cmd_merge_readiness_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        check_id = create_deterministic_merge_readiness_check(
            conn,
            config,
            worker_run_id=args.worker_run_id,
            engineering_review_id=args.engineering_review_id,
            operator_decision_id=args.operator_decision_id,
            conflict_paths=args.conflict_path,
            actor=args.actor,
        )
    print(check_id)


def cmd_merge_readiness_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(get_merge_readiness_check(conn, args.check_id), indent=2, sort_keys=True))


def cmd_merge_readiness_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(
            json.dumps(
                list_merge_readiness_checks(
                    conn,
                    worker_run_id=args.worker_run_id,
                    task_id=args.task_id,
                    project_id=args.project_id,
                    status=args.status,
                ),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_failure_report_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        report_id = create_failure_report(
            conn,
            config,
            FailureReportCreate(
                project_id=args.project_id,
                task_id=args.task_id,
                worker_run_id=args.worker_run_id,
                merge_readiness_check_id=args.merge_readiness_check_id,
                source_type=args.source_type,
                failure_class=args.failure_class,
                severity=args.severity,
                summary=args.summary,
                root_cause=args.root_cause,
                evidence_refs=args.evidence_ref,
                recommended_action=args.recommended_action,
                operator_attention_required=args.operator_attention,
                metadata=json.loads(args.metadata),
                status=args.status,
            ),
            actor=args.actor,
        )
    print(report_id)


def cmd_failure_report_triage(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        report_ids = create_failure_reports_for_merge_readiness(
            conn,
            config,
            merge_readiness_check_id=args.merge_readiness_check_id,
            actor=args.actor,
        )
    print(json.dumps(report_ids, indent=2, sort_keys=True))


def cmd_failure_report_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(get_failure_report(conn, args.report_id), indent=2, sort_keys=True))


def cmd_failure_report_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(
            json.dumps(
                list_failure_reports(
                    conn,
                    project_id=args.project_id,
                    task_id=args.task_id,
                    worker_run_id=args.worker_run_id,
                    merge_readiness_check_id=args.merge_readiness_check_id,
                    failure_class=args.failure_class,
                    status=args.status,
                ),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_reconciliation_propose(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        candidate_id = create_reconciliation_proposal_from_failure_report(
            conn,
            config,
            failure_report_id=args.failure_report_id,
            sprint_plan_id=args.sprint_plan_id,
            actor=args.actor,
        )
    print(candidate_id)


def cmd_post_merge_validation_create(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn, transaction(conn):
        validation_id = create_post_merge_validation(
            conn,
            config,
            PostMergeValidationCreate(
                merge_readiness_check_id=args.merge_readiness_check_id,
                commit_ref=args.commit_ref,
                commands_run=args.command_run,
                status=args.status,
                failures=args.failure,
                artifact_refs=args.artifact_ref,
                follow_up_recommendation=args.follow_up_recommendation,
                metadata=json.loads(args.metadata),
            ),
            actor=args.actor,
        )
    print(validation_id)


def cmd_post_merge_validation_show(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(json.dumps(get_post_merge_validation(conn, args.validation_id), indent=2, sort_keys=True))


def cmd_post_merge_validation_list(args: argparse.Namespace) -> None:
    _, conn = conn_from_args(args)
    with conn:
        print(
            json.dumps(
                list_post_merge_validations(
                    conn,
                    project_id=args.project_id,
                    task_id=args.task_id,
                    worker_run_id=args.worker_run_id,
                    merge_readiness_check_id=args.merge_readiness_check_id,
                    status=args.status,
                ),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_product_validation_collect(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    with conn:
        scenario_run = collect_product_scenario_run(conn, config, project_id=args.project_id)
    print(json.dumps(scenario_run.to_dict(), indent=2, sort_keys=True))


async def cmd_product_validation_run(args: argparse.Namespace) -> None:
    config, conn = conn_from_args(args)
    planning_factory = (
        lambda: CodexCliClient(
            model=args.model,
            sandbox=args.model_sandbox,
            timeout_seconds=args.model_timeout_seconds,
        )
        if args.execute_planning_models
        else None
    )
    pm_answers = None
    if args.pm_answers_file:
        payload = json.loads(Path(args.pm_answers_file).read_text(encoding="utf-8"))
        if not isinstance(payload, dict):
            raise ValueError("--pm-answers-file must contain a JSON object")
        pm_answers = payload
    with conn:
        result = await run_product_acceptance_suite_async(
            conn,
            config,
            options=ProductAcceptanceSuiteOptions(
                repo_path=args.repo_path,
                project_id=args.project_id,
                owned_paths=args.owned_path or ["pkg", "tests"],
                actor=args.actor,
                max_tool_rounds=args.max_edits,
                enforce_tool_loop=not args.allow_direct_edits,
                isolate_worktrees=args.isolate_worktrees,
                architecture_client_factory=planning_factory,
                engineering_lead_client_factory=planning_factory,
                sprint_planner_client_factory=planning_factory,
                pm_answers=pm_answers,
                approve_requirements=args.approve_requirements,
            ),
            client_factory=lambda: CodexCliClient(
                model=args.model,
                sandbox=args.model_sandbox,
                timeout_seconds=args.model_timeout_seconds,
            ),
            team_lead_client_factory=lambda: CodexCliClient(
                model=args.model,
                sandbox=args.model_sandbox,
                timeout_seconds=args.model_timeout_seconds,
            ),
        )
    print(json.dumps(result.to_dict(), indent=2, sort_keys=True))
