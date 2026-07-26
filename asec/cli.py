from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .approvals import list_approvals
from .architecture import (
    approve_architecture_package,
    create_architecture_decision,
    create_architecture_package,
    get_architecture_decision,
    get_architecture_package,
    list_architecture_decisions,
    list_architecture_packages,
    update_architecture_decision_status,
)
from .architecture_reviews import create_architecture_review, list_architecture_reviews
from .audit import list_events
from .capabilities import list_capabilities, upsert_capability
from .capability_reports import (
    create_capability_check_report,
    get_capability_check_report,
)
from .code_intelligence import (
    add_code_mapping_rule,
    create_empty_codebase_map,
    generate_code_file_embeddings,
    get_codebase_map,
    list_code_dependency_edges,
    list_code_embeddings,
    list_code_files,
    list_code_mapping_rules,
    list_code_symbols,
    list_codebase_maps,
    list_symbol_descriptions,
    scan_codebase_map,
)
from .code_audits import (
    create_code_audit,
    create_follow_up_task_candidates_from_code_audit,
    evaluate_code_audit_trigger,
    get_code_audit,
    get_code_audit_trigger,
    list_code_audit_triggers,
    list_code_audits,
)
from .config import Config
from .db import connect, init_db, transaction
from .evals.architecture_runner import (
    result_to_dict as architecture_result_to_dict,
    run_live as run_architecture_live,
    run_replay as run_architecture_replay,
    run_static as run_architecture_static,
)
from .evals.code_audit_runner import (
    result_to_dict as code_audit_eval_result_to_dict,
    run_live as run_code_audit_eval_live,
    run_replay as run_code_audit_eval_replay,
    run_static as run_code_audit_eval_static,
)
from .evals.follow_up_runner import (
    result_to_dict as follow_up_eval_result_to_dict,
    run_live as run_follow_up_eval_live,
    run_replay as run_follow_up_eval_replay,
    run_static as run_follow_up_eval_static,
)
from .evals.failure_triage_runner import (
    result_to_dict as failure_triage_eval_result_to_dict,
    run_live as run_failure_triage_eval_live,
    run_replay as run_failure_triage_eval_replay,
    run_static as run_failure_triage_eval_static,
)
from .evals.merge_readiness_runner import (
    result_to_dict as merge_readiness_eval_result_to_dict,
    run_live as run_merge_readiness_eval_live,
    run_replay as run_merge_readiness_eval_replay,
    run_static as run_merge_readiness_eval_static,
)
from .evals.pm_runner import result_to_dict, run_live, run_replay, run_static
from .evals.sprint_planning_runner import (
    result_to_dict as sprint_planning_result_to_dict,
    run_live as run_sprint_planning_live,
    run_replay as run_sprint_planning_replay,
    run_static as run_sprint_planning_static,
)
from .evals.worker_runner import (
    result_to_dict as worker_result_to_dict,
    run_live as run_worker_live,
    run_replay as run_worker_replay,
    run_static as run_worker_static,
)
from .evals.worker_review_runner import (
    result_to_dict as worker_review_result_to_dict,
    run_live as run_worker_review_live,
    run_replay as run_worker_review_replay,
    run_static as run_worker_review_static,
)
from .evals.worker_result_summary_runner import (
    result_to_dict as worker_result_summary_result_to_dict,
    run_live as run_worker_result_summary_live,
    run_replay as run_worker_result_summary_replay,
    run_static as run_worker_result_summary_static,
)
from .failure_triage import (
    create_failure_report,
    create_failure_reports_for_merge_readiness,
    get_failure_report,
    list_failure_reports,
)
from .locks import list_locks
from .merge_readiness import (
    create_deterministic_merge_readiness_check,
    get_merge_readiness_check,
    list_merge_readiness_checks,
)
from .model_clients.codex_cli import CodexCliClient
from .models import (
    ArchitectureDecisionCreate,
    ArchitecturePackageCreate,
    ArchitectureReviewCreate,
    CapabilityCheckReportCreate,
    CodeAuditCreate,
    FailureReportCreate,
    PostMergeValidationCreate,
    ProjectCreate,
    SprintPlanCreate,
    SprintTaskCandidateCreate,
    TaskCreate,
    TeamBoundaryCreate,
    ToolRequestCreate,
    WorkerDecisionCreate,
    WorkerResultCreate,
    WorkerReviewCreate,
    WorkerRunCreate,
)
from .models import InterviewTurnCreate, RequirementsUpdate
from .pm import answer_interview_turn, ask_next_questions, create_interview_turn, list_interview_turns
from .post_merge import create_post_merge_validation, get_post_merge_validation, list_post_merge_validations
from .projects import create_project, list_projects
from .prompts import list_prompts, register_prompt_seeds
from .requirements import (
    approve_requirements,
    check_completeness,
    get_requirements,
    reject_requirements,
    summarize_requirements,
    update_requirements,
)
from .requirements_history import list_requirements_history
from .reconciliation import create_reconciliation_proposal_from_failure_report
from .states import transition_task
from .sprint_plans import (
    approve_sprint_plan,
    create_sprint_plan,
    get_sprint_plan,
    list_sprint_plans,
    validate_sprint_approval_readiness,
)
from .sprint_tasks import (
    create_sprint_task_candidate,
    list_sprint_task_candidates,
    promote_sprint_task_candidates,
)
from .tasks import create_task, get_task
from .team_boundaries import create_team_boundary, list_team_boundaries
from .tools.executor import (
    approve_tool_request,
    create_tool_request,
    get_tool_request_trace,
    list_tool_request_summaries,
    run_tool_request,
)
from .workers import (
    create_worker_review,
    create_worker_run,
    decide_worker_run,
    get_worker_run,
    list_worker_reviews,
    list_worker_runs,
    submit_worker_result,
)


def main(argv: list[str] | None = None) -> None:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        args.func(args)
    except AttributeError:
        parser.print_help()
    except Exception as exc:
        print(f"error: {exc}", file=sys.stderr)
        raise SystemExit(1) from exc


def build_parser() -> argparse.ArgumentParser:
    parser = argparse.ArgumentParser(prog="asec")
    parser.add_argument("--root", default=".", help="Project root")
    sub = parser.add_subparsers()

    init_cmd = sub.add_parser("init")
    init_cmd.set_defaults(func=cmd_init)

    project = sub.add_parser("project")
    project_sub = project.add_subparsers()
    project_create = project_sub.add_parser("create")
    project_create.add_argument("--name", required=True)
    project_create.add_argument("--description", required=True)
    project_create.add_argument("--repo-path", default=".")
    project_create.add_argument("--owner", default="operator")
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

    pm = sub.add_parser("pm")
    pm_sub = pm.add_subparsers()
    pm_ask = pm_sub.add_parser("ask")
    pm_ask.add_argument("--project-id", required=True)
    pm_ask.add_argument("--limit", type=int, default=3)
    pm_ask.set_defaults(func=cmd_pm_ask)
    pm_record = pm_sub.add_parser("record")
    pm_record.add_argument("--project-id", required=True)
    pm_record.add_argument("--question", required=True)
    pm_record.add_argument("--answer")
    pm_record.set_defaults(func=cmd_pm_record)
    pm_answer = pm_sub.add_parser("answer")
    pm_answer.add_argument("turn_id")
    pm_answer.add_argument("--answer", required=True)
    pm_answer.set_defaults(func=cmd_pm_answer)
    pm_list = pm_sub.add_parser("list")
    pm_list.add_argument("--project-id", required=True)
    pm_list.set_defaults(func=cmd_pm_list)

    capability = sub.add_parser("capability")
    capability_sub = capability.add_subparsers()
    capability_check = capability_sub.add_parser("check")
    capability_check.add_argument("--project-id")
    capability_check.set_defaults(func=cmd_capability_check)
    capability_set = capability_sub.add_parser("set")
    capability_set.add_argument("--name", required=True)
    capability_set.add_argument("--kind", required=True)
    capability_set.add_argument("--status", required=True)
    capability_set.add_argument("--project-id")
    capability_set.set_defaults(func=cmd_capability_set)

    prompt = sub.add_parser("prompt")
    prompt_sub = prompt.add_subparsers()
    prompt_register = prompt_sub.add_parser("register-seeds")
    prompt_register.set_defaults(func=cmd_prompt_register)
    prompt_list = prompt_sub.add_parser("list")
    prompt_list.set_defaults(func=cmd_prompt_list)

    tool = sub.add_parser("tool")
    tool_sub = tool.add_subparsers()
    tool_request = tool_sub.add_parser("request")
    tool_request.add_argument("--tool-name", required=True)
    tool_request.add_argument("--agent", default="operator")
    tool_request.add_argument("--working-directory", default=".")
    tool_request.add_argument("--project-id")
    tool_request.add_argument("--task-id")
    tool_request.add_argument("--arguments", default="{}")
    tool_request.set_defaults(func=cmd_tool_request)
    tool_approve = tool_sub.add_parser("approve")
    tool_approve.add_argument("request_id")
    tool_approve.set_defaults(func=cmd_tool_approve)
    tool_run = tool_sub.add_parser("run")
    tool_run.add_argument("request_id")
    tool_run.set_defaults(func=cmd_tool_run)
    tool_show = tool_sub.add_parser("show")
    tool_show.add_argument("request_id")
    tool_show.set_defaults(func=cmd_tool_show)
    tool_list = tool_sub.add_parser("list")
    tool_list.add_argument("--project-id")
    tool_list.add_argument("--task-id")
    tool_list.set_defaults(func=cmd_tool_list)

    audit = sub.add_parser("audit")
    audit_sub = audit.add_subparsers()
    audit_show = audit_sub.add_parser("show")
    audit_show.add_argument("--limit", type=int, default=20)
    audit_show.set_defaults(func=cmd_audit_show)

    approval = sub.add_parser("approval")
    approval_sub = approval.add_subparsers()
    approval_list = approval_sub.add_parser("list")
    approval_list.add_argument("--target-type")
    approval_list.add_argument("--target-id")
    approval_list.add_argument("--project-id")
    approval_list.add_argument("--task-id")
    approval_list.set_defaults(func=cmd_approval_list)

    lock = sub.add_parser("lock")
    lock_sub = lock.add_subparsers()
    lock_list = lock_sub.add_parser("list")
    lock_list.set_defaults(func=cmd_lock_list)

    code_map = sub.add_parser("code-map")
    code_map_sub = code_map.add_subparsers()
    code_map_init = code_map_sub.add_parser("init")
    code_map_init.add_argument("--project-id", required=True)
    code_map_init.set_defaults(func=cmd_code_map_init)
    code_map_scan = code_map_sub.add_parser("scan")
    code_map_scan.add_argument("map_id")
    code_map_scan.add_argument("--actor", default="operator")
    code_map_scan.set_defaults(func=cmd_code_map_scan)
    code_map_show = code_map_sub.add_parser("show")
    code_map_show.add_argument("map_id")
    code_map_show.set_defaults(func=cmd_code_map_show)
    code_map_list = code_map_sub.add_parser("list")
    code_map_list.add_argument("--project-id")
    code_map_list.set_defaults(func=cmd_code_map_list)
    code_map_list_files = code_map_sub.add_parser("list-files")
    code_map_list_files.add_argument("map_id")
    code_map_list_files.set_defaults(func=cmd_code_map_list_files)
    code_map_list_symbols = code_map_sub.add_parser("list-symbols")
    code_map_list_symbols.add_argument("map_id")
    code_map_list_symbols.set_defaults(func=cmd_code_map_list_symbols)
    code_map_list_symbol_descriptions = code_map_sub.add_parser("list-symbol-descriptions")
    code_map_list_symbol_descriptions.add_argument("map_id")
    code_map_list_symbol_descriptions.set_defaults(func=cmd_code_map_list_symbol_descriptions)
    code_map_list_dependencies = code_map_sub.add_parser("list-dependencies")
    code_map_list_dependencies.add_argument("map_id")
    code_map_list_dependencies.set_defaults(func=cmd_code_map_list_dependencies)
    code_map_embed = code_map_sub.add_parser("embed")
    code_map_embed.add_argument("map_id")
    code_map_embed.add_argument("--actor", default="operator")
    code_map_embed.set_defaults(func=cmd_code_map_embed)
    code_map_list_embeddings = code_map_sub.add_parser("list-embeddings")
    code_map_list_embeddings.add_argument("map_id")
    code_map_list_embeddings.set_defaults(func=cmd_code_map_list_embeddings)
    code_map_rule = code_map_sub.add_parser("rule")
    code_map_rule_sub = code_map_rule.add_subparsers()
    code_map_rule_add = code_map_rule_sub.add_parser("add")
    code_map_rule_add.add_argument("map_id")
    code_map_rule_add.add_argument("--type", required=True, choices=["ignore", "generated", "source_root", "test_root"])
    code_map_rule_add.add_argument("--path", required=True)
    code_map_rule_add.add_argument("--actor", default="operator")
    code_map_rule_add.set_defaults(func=cmd_code_map_rule_add)
    code_map_rule_list = code_map_rule_sub.add_parser("list")
    code_map_rule_list.add_argument("map_id")
    code_map_rule_list.set_defaults(func=cmd_code_map_rule_list)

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
    architecture_package_list = architecture_package_sub.add_parser("list")
    architecture_package_list.add_argument("--project-id")
    architecture_package_list.set_defaults(func=cmd_architecture_package_list)
    architecture_package_show = architecture_package_sub.add_parser("show")
    architecture_package_show.add_argument("package_id")
    architecture_package_show.set_defaults(func=cmd_architecture_package_show)
    architecture_package_approve = architecture_package_sub.add_parser("approve")
    architecture_package_approve.add_argument("package_id")
    architecture_package_approve.add_argument("--actor", default="operator")
    architecture_package_approve.add_argument("--reason")
    architecture_package_approve.set_defaults(func=cmd_architecture_package_approve)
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
    architecture_adr_list = architecture_adr_sub.add_parser("list")
    architecture_adr_list.add_argument("--project-id")
    architecture_adr_list.set_defaults(func=cmd_architecture_adr_list)
    architecture_adr_show = architecture_adr_sub.add_parser("show")
    architecture_adr_show.add_argument("decision_id")
    architecture_adr_show.set_defaults(func=cmd_architecture_adr_show)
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
    architecture_review_list = architecture_review_sub.add_parser("list")
    architecture_review_list.add_argument("--package-id", required=True)
    architecture_review_list.set_defaults(func=cmd_architecture_review_list)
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
    architecture_boundary_list = architecture_boundary_sub.add_parser("list")
    architecture_boundary_list.add_argument("--package-id", required=True)
    architecture_boundary_list.set_defaults(func=cmd_architecture_boundary_list)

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
    sprint_plan_approve = sprint_plan_sub.add_parser("approve")
    sprint_plan_approve.add_argument("plan_id")
    sprint_plan_approve.add_argument("--actor", default="operator")
    sprint_plan_approve.add_argument("--reason")
    sprint_plan_approve.set_defaults(func=cmd_sprint_plan_approve)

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
    sprint_task_list = sprint_task_sub.add_parser("list")
    sprint_task_list.add_argument("--sprint-plan-id")
    sprint_task_list.add_argument("--project-id")
    sprint_task_list.add_argument("--team-boundary-id")
    sprint_task_list.set_defaults(func=cmd_sprint_task_list)
    sprint_task_promote = sprint_task_sub.add_parser("promote")
    sprint_task_promote.add_argument("--sprint-plan-id", required=True)
    sprint_task_promote.add_argument("--actor", default="operator")
    sprint_task_promote.set_defaults(func=cmd_sprint_task_promote)

    sprint_capability = sprint_sub.add_parser("capability-check")
    sprint_capability.add_argument("--sprint-plan-id", required=True)
    sprint_capability.add_argument("--waive", action="append", default=[])
    sprint_capability.add_argument("--actor", default="operator")
    sprint_capability.set_defaults(func=cmd_sprint_capability_check)

    worker = sub.add_parser("worker")
    worker_sub = worker.add_subparsers()
    worker_run = worker_sub.add_parser("run")
    worker_run_sub = worker_run.add_subparsers()
    worker_run_create = worker_run_sub.add_parser("create")
    worker_run_create.add_argument("--task-id", required=True)
    worker_run_create.add_argument("--plan")
    worker_run_create.add_argument("--started-by", default="operator")
    worker_run_create.add_argument("--metadata", default="{}")
    worker_run_create.add_argument("--actor", default="operator")
    worker_run_create.set_defaults(func=cmd_worker_run_create)
    worker_run_show = worker_run_sub.add_parser("show")
    worker_run_show.add_argument("worker_run_id")
    worker_run_show.set_defaults(func=cmd_worker_run_show)
    worker_run_list = worker_run_sub.add_parser("list")
    worker_run_list.add_argument("--task-id")
    worker_run_list.add_argument("--project-id")
    worker_run_list.add_argument("--status")
    worker_run_list.set_defaults(func=cmd_worker_run_list)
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
    worker_result_submit.add_argument("--actor", default="worker")
    worker_result_submit.set_defaults(func=cmd_worker_result_submit)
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
    worker_review_create.set_defaults(func=cmd_worker_review_create)
    worker_review_list = worker_review_sub.add_parser("list")
    worker_review_list.add_argument("--worker-run-id")
    worker_review_list.add_argument("--task-id")
    worker_review_list.set_defaults(func=cmd_worker_review_list)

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
    failure_report_create.add_argument("--metadata", default="{}")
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
    post_merge_validation_create.add_argument("--metadata", default="{}")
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

    code_audit = sub.add_parser("code-audit")
    code_audit_sub = code_audit.add_subparsers()
    code_audit_trigger = code_audit_sub.add_parser("trigger")
    code_audit_trigger_sub = code_audit_trigger.add_subparsers()
    code_audit_trigger_evaluate = code_audit_trigger_sub.add_parser("evaluate")
    code_audit_trigger_evaluate.add_argument("--worker-run-id", required=True)
    code_audit_trigger_evaluate.add_argument("--actor", default="operator")
    code_audit_trigger_evaluate.set_defaults(func=cmd_code_audit_trigger_evaluate)
    code_audit_trigger_show = code_audit_trigger_sub.add_parser("show")
    code_audit_trigger_show.add_argument("trigger_id")
    code_audit_trigger_show.set_defaults(func=cmd_code_audit_trigger_show)
    code_audit_trigger_list = code_audit_trigger_sub.add_parser("list")
    code_audit_trigger_list.add_argument("--project-id")
    code_audit_trigger_list.add_argument("--status")
    code_audit_trigger_list.set_defaults(func=cmd_code_audit_trigger_list)
    code_audit_report = code_audit_sub.add_parser("report")
    code_audit_report_sub = code_audit_report.add_subparsers()
    code_audit_report_create = code_audit_report_sub.add_parser("create")
    code_audit_report_create.add_argument("--project-id", required=True)
    code_audit_report_create.add_argument("--reviewer-role", default="engineering_lead")
    code_audit_report_create.add_argument("--verdict", required=True)
    code_audit_report_create.add_argument("--trigger-id")
    code_audit_report_create.add_argument("--summary")
    code_audit_report_create.add_argument("--finding-json", action="append", default=[])
    code_audit_report_create.add_argument("--recommendation", action="append", default=[])
    code_audit_report_create.add_argument("--follow-up-json", action="append", default=[])
    code_audit_report_create.add_argument("--changed-file", action="append", default=[])
    code_audit_report_create.add_argument("--worker-run-id", action="append", default=[])
    code_audit_report_create.add_argument("--notes")
    code_audit_report_create.add_argument("--actor", default="engineering_lead")
    code_audit_report_create.set_defaults(func=cmd_code_audit_report_create)
    code_audit_report_show = code_audit_report_sub.add_parser("show")
    code_audit_report_show.add_argument("audit_id")
    code_audit_report_show.set_defaults(func=cmd_code_audit_report_show)
    code_audit_report_list = code_audit_report_sub.add_parser("list")
    code_audit_report_list.add_argument("--project-id")
    code_audit_report_list.add_argument("--trigger-id")
    code_audit_report_list.set_defaults(func=cmd_code_audit_report_list)
    code_audit_follow_up = code_audit_sub.add_parser("follow-up")
    code_audit_follow_up_sub = code_audit_follow_up.add_subparsers()
    code_audit_follow_up_create = code_audit_follow_up_sub.add_parser("create")
    code_audit_follow_up_create.add_argument("--audit-id", required=True)
    code_audit_follow_up_create.add_argument("--sprint-plan-id", required=True)
    code_audit_follow_up_create.add_argument("--actor", default="engineering_lead")
    code_audit_follow_up_create.set_defaults(func=cmd_code_audit_follow_up_create)

    eval_cmd = sub.add_parser("eval")
    eval_sub = eval_cmd.add_subparsers()
    eval_pm = eval_sub.add_parser("pm")
    eval_pm_sub = eval_pm.add_subparsers()
    eval_pm_static = eval_pm_sub.add_parser("static")
    eval_pm_static.add_argument("--limit", type=int)
    eval_pm_static.set_defaults(func=cmd_eval_pm_static)
    eval_pm_replay = eval_pm_sub.add_parser("replay")
    eval_pm_replay.add_argument("--run-path")
    eval_pm_replay.add_argument("--limit", type=int)
    eval_pm_replay.set_defaults(func=cmd_eval_pm_replay)
    eval_pm_live = eval_pm_sub.add_parser("live")
    eval_pm_live.add_argument("--limit", type=int)
    eval_pm_live.add_argument("--run-name", default="latest")
    eval_pm_live.add_argument("--execute", action="store_true", help="Actually call Codex CLI instead of dry-run")
    eval_pm_live.set_defaults(func=cmd_eval_pm_live)
    eval_architecture = eval_sub.add_parser("architecture")
    eval_architecture_sub = eval_architecture.add_subparsers()
    eval_architecture_static = eval_architecture_sub.add_parser("static")
    eval_architecture_static.add_argument("--limit", type=int)
    eval_architecture_static.set_defaults(func=cmd_eval_architecture_static)
    eval_architecture_replay = eval_architecture_sub.add_parser("replay")
    eval_architecture_replay.add_argument("--run-path")
    eval_architecture_replay.add_argument("--limit", type=int)
    eval_architecture_replay.set_defaults(func=cmd_eval_architecture_replay)
    eval_architecture_live = eval_architecture_sub.add_parser("live")
    eval_architecture_live.add_argument("--limit", type=int)
    eval_architecture_live.add_argument("--run-name", default="latest")
    eval_architecture_live.add_argument("--execute", action="store_true", help="Actually call Codex CLI instead of dry-run")
    eval_architecture_live.set_defaults(func=cmd_eval_architecture_live)
    eval_sprint_planning = eval_sub.add_parser("sprint-planning")
    eval_sprint_planning_sub = eval_sprint_planning.add_subparsers()
    eval_sprint_planning_static = eval_sprint_planning_sub.add_parser("static")
    eval_sprint_planning_static.add_argument("--limit", type=int)
    eval_sprint_planning_static.set_defaults(func=cmd_eval_sprint_planning_static)
    eval_sprint_planning_replay = eval_sprint_planning_sub.add_parser("replay")
    eval_sprint_planning_replay.add_argument("--run-path")
    eval_sprint_planning_replay.add_argument("--limit", type=int)
    eval_sprint_planning_replay.set_defaults(func=cmd_eval_sprint_planning_replay)
    eval_sprint_planning_live = eval_sprint_planning_sub.add_parser("live")
    eval_sprint_planning_live.add_argument("--limit", type=int)
    eval_sprint_planning_live.add_argument("--run-name", default="latest")
    eval_sprint_planning_live.add_argument(
        "--execute",
        action="store_true",
        help="Actually call Codex CLI instead of dry-run",
    )
    eval_sprint_planning_live.set_defaults(func=cmd_eval_sprint_planning_live)
    eval_worker = eval_sub.add_parser("worker")
    eval_worker_sub = eval_worker.add_subparsers()
    eval_worker_static = eval_worker_sub.add_parser("static")
    eval_worker_static.add_argument("--limit", type=int)
    eval_worker_static.set_defaults(func=cmd_eval_worker_static)
    eval_worker_replay = eval_worker_sub.add_parser("replay")
    eval_worker_replay.add_argument("--run-path")
    eval_worker_replay.add_argument("--limit", type=int)
    eval_worker_replay.set_defaults(func=cmd_eval_worker_replay)
    eval_worker_live = eval_worker_sub.add_parser("live")
    eval_worker_live.add_argument("--limit", type=int)
    eval_worker_live.add_argument("--run-name", default="latest")
    eval_worker_live.add_argument("--execute", action="store_true", help="Actually call Codex CLI instead of dry-run")
    eval_worker_live.set_defaults(func=cmd_eval_worker_live)
    eval_worker_result_summary = eval_sub.add_parser("worker-result-summary")
    eval_worker_result_summary_sub = eval_worker_result_summary.add_subparsers()
    eval_worker_result_summary_static = eval_worker_result_summary_sub.add_parser("static")
    eval_worker_result_summary_static.add_argument("--limit", type=int)
    eval_worker_result_summary_static.set_defaults(func=cmd_eval_worker_result_summary_static)
    eval_worker_result_summary_replay = eval_worker_result_summary_sub.add_parser("replay")
    eval_worker_result_summary_replay.add_argument("--run-path")
    eval_worker_result_summary_replay.add_argument("--limit", type=int)
    eval_worker_result_summary_replay.set_defaults(func=cmd_eval_worker_result_summary_replay)
    eval_worker_result_summary_live = eval_worker_result_summary_sub.add_parser("live")
    eval_worker_result_summary_live.add_argument("--limit", type=int)
    eval_worker_result_summary_live.add_argument("--run-name", default="latest")
    eval_worker_result_summary_live.add_argument(
        "--execute",
        action="store_true",
        help="Actually call Codex CLI instead of dry-run",
    )
    eval_worker_result_summary_live.set_defaults(func=cmd_eval_worker_result_summary_live)
    eval_worker_review = eval_sub.add_parser("worker-review")
    eval_worker_review_sub = eval_worker_review.add_subparsers()
    eval_worker_review_static = eval_worker_review_sub.add_parser("static")
    eval_worker_review_static.add_argument("--limit", type=int)
    eval_worker_review_static.set_defaults(func=cmd_eval_worker_review_static)
    eval_worker_review_replay = eval_worker_review_sub.add_parser("replay")
    eval_worker_review_replay.add_argument("--run-path")
    eval_worker_review_replay.add_argument("--limit", type=int)
    eval_worker_review_replay.set_defaults(func=cmd_eval_worker_review_replay)
    eval_worker_review_live = eval_worker_review_sub.add_parser("live")
    eval_worker_review_live.add_argument("--limit", type=int)
    eval_worker_review_live.add_argument("--run-name", default="latest")
    eval_worker_review_live.add_argument(
        "--execute",
        action="store_true",
        help="Actually call Codex CLI instead of dry-run",
    )
    eval_worker_review_live.set_defaults(func=cmd_eval_worker_review_live)
    eval_code_audit = eval_sub.add_parser("code-audit")
    eval_code_audit_sub = eval_code_audit.add_subparsers()
    eval_code_audit_static = eval_code_audit_sub.add_parser("static")
    eval_code_audit_static.add_argument("--limit", type=int)
    eval_code_audit_static.set_defaults(func=cmd_eval_code_audit_static)
    eval_code_audit_replay = eval_code_audit_sub.add_parser("replay")
    eval_code_audit_replay.add_argument("--run-path")
    eval_code_audit_replay.add_argument("--limit", type=int)
    eval_code_audit_replay.set_defaults(func=cmd_eval_code_audit_replay)
    eval_code_audit_live = eval_code_audit_sub.add_parser("live")
    eval_code_audit_live.add_argument("--limit", type=int)
    eval_code_audit_live.add_argument("--run-name", default="latest")
    eval_code_audit_live.add_argument(
        "--execute",
        action="store_true",
        help="Actually call Codex CLI instead of dry-run",
    )
    eval_code_audit_live.set_defaults(func=cmd_eval_code_audit_live)
    eval_follow_up = eval_sub.add_parser("follow-up")
    eval_follow_up_sub = eval_follow_up.add_subparsers()
    eval_follow_up_static = eval_follow_up_sub.add_parser("static")
    eval_follow_up_static.add_argument("--limit", type=int)
    eval_follow_up_static.set_defaults(func=cmd_eval_follow_up_static)
    eval_follow_up_replay = eval_follow_up_sub.add_parser("replay")
    eval_follow_up_replay.add_argument("--run-path")
    eval_follow_up_replay.add_argument("--limit", type=int)
    eval_follow_up_replay.set_defaults(func=cmd_eval_follow_up_replay)
    eval_follow_up_live = eval_follow_up_sub.add_parser("live")
    eval_follow_up_live.add_argument("--limit", type=int)
    eval_follow_up_live.add_argument("--run-name", default="latest")
    eval_follow_up_live.add_argument(
        "--execute",
        action="store_true",
        help="Actually call Codex CLI instead of dry-run",
    )
    eval_follow_up_live.set_defaults(func=cmd_eval_follow_up_live)
    eval_merge_readiness = eval_sub.add_parser("merge-readiness")
    eval_merge_readiness_sub = eval_merge_readiness.add_subparsers()
    eval_merge_readiness_static = eval_merge_readiness_sub.add_parser("static")
    eval_merge_readiness_static.add_argument("--limit", type=int)
    eval_merge_readiness_static.set_defaults(func=cmd_eval_merge_readiness_static)
    eval_merge_readiness_replay = eval_merge_readiness_sub.add_parser("replay")
    eval_merge_readiness_replay.add_argument("--run-path")
    eval_merge_readiness_replay.add_argument("--limit", type=int)
    eval_merge_readiness_replay.set_defaults(func=cmd_eval_merge_readiness_replay)
    eval_merge_readiness_live = eval_merge_readiness_sub.add_parser("live")
    eval_merge_readiness_live.add_argument("--limit", type=int)
    eval_merge_readiness_live.add_argument("--run-name", default="latest")
    eval_merge_readiness_live.add_argument(
        "--execute",
        action="store_true",
        help="Actually call Codex CLI instead of dry-run",
    )
    eval_merge_readiness_live.set_defaults(func=cmd_eval_merge_readiness_live)
    eval_failure_triage = eval_sub.add_parser("failure-triage")
    eval_failure_triage_sub = eval_failure_triage.add_subparsers()
    eval_failure_triage_static = eval_failure_triage_sub.add_parser("static")
    eval_failure_triage_static.add_argument("--limit", type=int)
    eval_failure_triage_static.set_defaults(func=cmd_eval_failure_triage_static)
    eval_failure_triage_replay = eval_failure_triage_sub.add_parser("replay")
    eval_failure_triage_replay.add_argument("--run-path")
    eval_failure_triage_replay.add_argument("--limit", type=int)
    eval_failure_triage_replay.set_defaults(func=cmd_eval_failure_triage_replay)
    eval_failure_triage_live = eval_failure_triage_sub.add_parser("live")
    eval_failure_triage_live.add_argument("--limit", type=int)
    eval_failure_triage_live.add_argument("--run-name", default="latest")
    eval_failure_triage_live.add_argument(
        "--execute",
        action="store_true",
        help="Actually call Codex CLI instead of dry-run",
    )
    eval_failure_triage_live.set_defaults(func=cmd_eval_failure_triage_live)

    return parser


def _config(args: argparse.Namespace) -> Config:
    return Config.from_root(args.root)


def _conn(args: argparse.Namespace):
    config = _config(args)
    init_db(config)
    return config, connect(config)


def cmd_init(args: argparse.Namespace) -> None:
    config = _config(args)
    init_db(config)
    print(f"initialized {config.state_dir}")


def cmd_project_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        project_id = create_project(
            conn,
            config,
            ProjectCreate(args.name, args.description, args.repo_path, args.owner),
        )
    print(project_id)


def cmd_project_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_rows(list_projects(conn))


def cmd_task_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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
    _, conn = _conn(args)
    with conn:
        row = get_task(conn, args.task_id)
        _print_row(row)


def cmd_task_transition(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        transition_task(conn, config, task_id=args.task_id, new_status=args.status)
    print(f"{args.task_id} -> {args.status}")


def cmd_requirements_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_row(get_requirements(conn, args.project_id))


def cmd_requirements_update(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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
    _, conn = _conn(args)
    with conn:
        print(json.dumps(check_completeness(conn, args.project_id), indent=2, sort_keys=True))


def cmd_requirements_summarize(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        summary = summarize_requirements(conn, config, args.project_id)
    print(summary)


def cmd_requirements_approve(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        approve_requirements(conn, config, args.project_id)
    print(f"approved requirements for {args.project_id}")


def cmd_requirements_reject(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        reject_requirements(conn, config, args.project_id)
    print(f"rejected requirements for {args.project_id}")


def cmd_requirements_history(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_rows(list_requirements_history(conn, args.project_id))


def cmd_pm_ask(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        questions = ask_next_questions(conn, config, args.project_id, limit=args.limit)
    print("\n".join(questions))


def cmd_pm_record(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        turn_id = create_interview_turn(
            conn,
            config,
            InterviewTurnCreate(project_id=args.project_id, question=args.question, answer=args.answer),
        )
    print(turn_id)


def cmd_pm_answer(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        answer_interview_turn(conn, config, args.turn_id, args.answer)
    print(f"answered {args.turn_id}")


def cmd_pm_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_rows(list_interview_turns(conn, args.project_id))


def cmd_capability_check(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_rows(list_capabilities(conn, args.project_id))


def cmd_capability_set(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn, transaction(conn):
        cap_id = upsert_capability(
            conn,
            name=args.name,
            kind=args.kind,
            status=args.status,
            project_id=args.project_id,
            config=config,
        )
    print(cap_id)


def cmd_prompt_register(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        ids = register_prompt_seeds(conn, config)
    print("\n".join(ids))


def cmd_prompt_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_rows(list_prompts(conn))


def cmd_tool_request(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    parsed_args = json.loads(args.arguments)
    with conn, transaction(conn):
        request_id = create_tool_request(
            conn,
            config,
            ToolRequestCreate(
                requesting_agent=args.agent,
                tool_name=args.tool_name,
                arguments=parsed_args,
                working_directory=args.working_directory,
                project_id=args.project_id,
                task_id=args.task_id,
            ),
        )
    print(request_id)


def cmd_tool_approve(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        approve_tool_request(conn, config, args.request_id)
    print(f"approved {args.request_id}")


def cmd_tool_run(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        result = run_tool_request(conn, config, args.request_id)
    print(json.dumps(result.__dict__, indent=2, sort_keys=True))


def cmd_tool_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(get_tool_request_trace(conn, args.request_id), indent=2, sort_keys=True))


def cmd_tool_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(
            json.dumps(
                list_tool_request_summaries(conn, project_id=args.project_id, task_id=args.task_id),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_audit_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_rows(list_events(conn, args.limit))


def cmd_approval_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_rows(
            list_approvals(
                conn,
                target_type=args.target_type,
                target_id=args.target_id,
                project_id=args.project_id,
                task_id=args.task_id,
            )
        )


def cmd_lock_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn, transaction(conn):
        _print_rows(list_locks(conn))


def cmd_code_map_init(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        project = conn.execute("SELECT * FROM projects WHERE id = ?", (args.project_id,)).fetchone()
        if project is None:
            raise ValueError(f"project not found: {args.project_id}")
        map_id = create_empty_codebase_map(
            conn,
            config,
            project_id=args.project_id,
            repo_path=project["repo_path"],
        )
    print(map_id)


def cmd_code_map_scan(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        result = scan_codebase_map(conn, config, args.map_id, actor=args.actor)
    print(json.dumps(result, indent=2, sort_keys=True))


def cmd_code_map_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(get_codebase_map(conn, args.map_id), indent=2, sort_keys=True))


def cmd_code_map_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(list_codebase_maps(conn, project_id=args.project_id), indent=2, sort_keys=True))


def cmd_code_map_list_files(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(list_code_files(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))


def cmd_code_map_list_symbols(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(list_code_symbols(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))


def cmd_code_map_list_symbol_descriptions(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(list_symbol_descriptions(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))


def cmd_code_map_list_dependencies(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(list_code_dependency_edges(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))


def cmd_code_map_embed(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        result = generate_code_file_embeddings(conn, config, args.map_id, actor=args.actor)
    print(json.dumps(result, indent=2, sort_keys=True))


def cmd_code_map_list_embeddings(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(list_code_embeddings(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))


def cmd_code_map_rule_add(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        rule_id = add_code_mapping_rule(
            conn,
            config,
            codebase_map_id=args.map_id,
            rule_type=args.type,
            path_pattern=args.path,
            actor=args.actor,
        )
    print(rule_id)


def cmd_code_map_rule_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(list_code_mapping_rules(conn, codebase_map_id=args.map_id), indent=2, sort_keys=True))


def cmd_architecture_package_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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
    _, conn = _conn(args)
    with conn:
        _print_rows(list_architecture_packages(conn, args.project_id))


def cmd_architecture_package_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_row(get_architecture_package(conn, args.package_id))


def cmd_architecture_package_approve(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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


def cmd_architecture_adr_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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
    _, conn = _conn(args)
    with conn:
        _print_rows(list_architecture_decisions(conn, args.project_id))


def cmd_architecture_adr_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_row(get_architecture_decision(conn, args.decision_id))


def cmd_architecture_adr_status(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        changed = update_architecture_decision_status(conn, config, args.decision_id, args.status)
    status = args.status if changed else f"already {args.status}"
    print(f"{args.decision_id} {status}")


def cmd_architecture_review_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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
    _, conn = _conn(args)
    with conn:
        _print_rows(list_architecture_reviews(conn, args.package_id))


def cmd_architecture_boundary_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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
    _, conn = _conn(args)
    with conn:
        _print_rows(list_team_boundaries(conn, args.package_id))


def cmd_sprint_plan_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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
    _, conn = _conn(args)
    with conn:
        _print_rows(
            list_sprint_plans(
                conn,
                project_id=args.project_id,
                architecture_package_id=args.architecture_package_id,
            )
        )


def cmd_sprint_plan_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_row(get_sprint_plan(conn, args.plan_id))


def cmd_sprint_plan_readiness(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(validate_sprint_approval_readiness(conn, args.plan_id), indent=2, sort_keys=True))


def cmd_sprint_plan_approve(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        changed = approve_sprint_plan(conn, config, args.plan_id, actor=args.actor, reason=args.reason)
    status = "approved" if changed else "already approved"
    print(f"{args.plan_id} {status}")


def cmd_sprint_task_add(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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
    _, conn = _conn(args)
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
    config, conn = _conn(args)
    with conn, transaction(conn):
        task_ids = promote_sprint_task_candidates(conn, config, args.sprint_plan_id, actor=args.actor)
    print("\n".join(task_ids))


def cmd_sprint_capability_check(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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


def cmd_worker_run_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        run_id = create_worker_run(
            conn,
            config,
            WorkerRunCreate(
                task_id=args.task_id,
                plan=_parse_optional_json(args.plan),
                started_by=args.started_by,
                metadata=json.loads(args.metadata),
            ),
            actor=args.actor,
        )
    print(run_id)


def cmd_worker_run_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(get_worker_run(conn, args.worker_run_id), indent=2, sort_keys=True))


def cmd_worker_run_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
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


def cmd_worker_run_decide(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        approval_id = decide_worker_run(
            conn,
            config,
            WorkerDecisionCreate(
                worker_run_id=args.worker_run_id,
                decision=args.decision,
                actor=args.actor,
                reason=args.reason,
            ),
        )
    print(approval_id)


def cmd_worker_result_submit(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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
            ),
            actor=args.actor,
        )
    print(result_ref)


def cmd_worker_review_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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


def cmd_worker_review_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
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


def cmd_merge_readiness_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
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
    _, conn = _conn(args)
    with conn:
        print(json.dumps(get_merge_readiness_check(conn, args.check_id), indent=2, sort_keys=True))


def cmd_merge_readiness_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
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
    config, conn = _conn(args)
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
    config, conn = _conn(args)
    with conn, transaction(conn):
        report_ids = create_failure_reports_for_merge_readiness(
            conn,
            config,
            merge_readiness_check_id=args.merge_readiness_check_id,
            actor=args.actor,
        )
    print(json.dumps(report_ids, indent=2, sort_keys=True))


def cmd_failure_report_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(get_failure_report(conn, args.report_id), indent=2, sort_keys=True))


def cmd_failure_report_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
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
    config, conn = _conn(args)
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
    config, conn = _conn(args)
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
    _, conn = _conn(args)
    with conn:
        print(json.dumps(get_post_merge_validation(conn, args.validation_id), indent=2, sort_keys=True))


def cmd_post_merge_validation_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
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


def cmd_code_audit_trigger_evaluate(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        trigger_id = evaluate_code_audit_trigger(
            conn,
            config,
            worker_run_id=args.worker_run_id,
            actor=args.actor,
        )
    print(trigger_id or "")


def cmd_code_audit_trigger_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(get_code_audit_trigger(conn, args.trigger_id), indent=2, sort_keys=True))


def cmd_code_audit_trigger_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(
            json.dumps(
                list_code_audit_triggers(conn, project_id=args.project_id, status=args.status),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_code_audit_report_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        audit_id = create_code_audit(
            conn,
            config,
            CodeAuditCreate(
                project_id=args.project_id,
                reviewer_role=args.reviewer_role,
                verdict=args.verdict,
                trigger_id=args.trigger_id,
                summary=args.summary,
                findings=_parse_json_objects(args.finding_json, "finding-json"),
                recommendations=args.recommendation,
                follow_up_proposals=_parse_json_objects(args.follow_up_json, "follow-up-json"),
                changed_files_reviewed=args.changed_file,
                worker_run_ids_reviewed=args.worker_run_id,
                notes=args.notes,
            ),
            actor=args.actor,
        )
    print(audit_id)


def cmd_code_audit_report_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(json.dumps(get_code_audit(conn, args.audit_id), indent=2, sort_keys=True))


def cmd_code_audit_report_list(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        print(
            json.dumps(
                list_code_audits(conn, project_id=args.project_id, trigger_id=args.trigger_id),
                indent=2,
                sort_keys=True,
            )
        )


def cmd_code_audit_follow_up_create(args: argparse.Namespace) -> None:
    config, conn = _conn(args)
    with conn, transaction(conn):
        candidate_ids = create_follow_up_task_candidates_from_code_audit(
            conn,
            config,
            audit_id=args.audit_id,
            sprint_plan_id=args.sprint_plan_id,
            actor=args.actor,
        )
    print("\n".join(candidate_ids))


def cmd_eval_pm_static(args: argparse.Namespace) -> None:
    result = run_static(_config(args), limit=args.limit)
    _print_eval_result(result)


def cmd_eval_pm_replay(args: argparse.Namespace) -> None:
    result = run_replay(_config(args), run_path=args.run_path, limit=args.limit)
    _print_eval_result(result)


def cmd_eval_pm_live(args: argparse.Namespace) -> None:
    client = CodexCliClient(dry_run=not args.execute)
    result = run_live(_config(args), client, limit=args.limit, run_name=args.run_name)
    _print_eval_result(result)


def cmd_eval_architecture_static(args: argparse.Namespace) -> None:
    result = run_architecture_static(_config(args), limit=args.limit)
    _print_architecture_eval_result(result)


def cmd_eval_architecture_replay(args: argparse.Namespace) -> None:
    result = run_architecture_replay(_config(args), run_path=args.run_path, limit=args.limit)
    _print_architecture_eval_result(result)


def cmd_eval_architecture_live(args: argparse.Namespace) -> None:
    client = CodexCliClient(dry_run=not args.execute)
    result = run_architecture_live(_config(args), client, limit=args.limit, run_name=args.run_name)
    _print_architecture_eval_result(result)


def cmd_eval_sprint_planning_static(args: argparse.Namespace) -> None:
    result = run_sprint_planning_static(_config(args), limit=args.limit)
    _print_sprint_planning_eval_result(result)


def cmd_eval_sprint_planning_replay(args: argparse.Namespace) -> None:
    result = run_sprint_planning_replay(_config(args), run_path=args.run_path, limit=args.limit)
    _print_sprint_planning_eval_result(result)


def cmd_eval_sprint_planning_live(args: argparse.Namespace) -> None:
    client = CodexCliClient(dry_run=not args.execute)
    result = run_sprint_planning_live(_config(args), client, limit=args.limit, run_name=args.run_name)
    _print_sprint_planning_eval_result(result)


def cmd_eval_worker_static(args: argparse.Namespace) -> None:
    result = run_worker_static(_config(args), limit=args.limit)
    _print_worker_eval_result(result)


def cmd_eval_worker_replay(args: argparse.Namespace) -> None:
    result = run_worker_replay(_config(args), run_path=args.run_path, limit=args.limit)
    _print_worker_eval_result(result)


def cmd_eval_worker_live(args: argparse.Namespace) -> None:
    client = CodexCliClient(dry_run=not args.execute)
    result = run_worker_live(_config(args), client, limit=args.limit, run_name=args.run_name)
    _print_worker_eval_result(result)


def cmd_eval_worker_result_summary_static(args: argparse.Namespace) -> None:
    result = run_worker_result_summary_static(_config(args), limit=args.limit)
    _print_worker_result_summary_eval_result(result)


def cmd_eval_worker_result_summary_replay(args: argparse.Namespace) -> None:
    result = run_worker_result_summary_replay(_config(args), run_path=args.run_path, limit=args.limit)
    _print_worker_result_summary_eval_result(result)


def cmd_eval_worker_result_summary_live(args: argparse.Namespace) -> None:
    client = CodexCliClient(dry_run=not args.execute)
    result = run_worker_result_summary_live(_config(args), client, limit=args.limit, run_name=args.run_name)
    _print_worker_result_summary_eval_result(result)


def cmd_eval_worker_review_static(args: argparse.Namespace) -> None:
    result = run_worker_review_static(_config(args), limit=args.limit)
    _print_worker_review_eval_result(result)


def cmd_eval_worker_review_replay(args: argparse.Namespace) -> None:
    result = run_worker_review_replay(_config(args), run_path=args.run_path, limit=args.limit)
    _print_worker_review_eval_result(result)


def cmd_eval_worker_review_live(args: argparse.Namespace) -> None:
    client = CodexCliClient(dry_run=not args.execute)
    result = run_worker_review_live(_config(args), client, limit=args.limit, run_name=args.run_name)
    _print_worker_review_eval_result(result)


def cmd_eval_code_audit_static(args: argparse.Namespace) -> None:
    result = run_code_audit_eval_static(_config(args), limit=args.limit)
    _print_code_audit_eval_result(result)


def cmd_eval_code_audit_replay(args: argparse.Namespace) -> None:
    result = run_code_audit_eval_replay(_config(args), run_path=args.run_path, limit=args.limit)
    _print_code_audit_eval_result(result)


def cmd_eval_code_audit_live(args: argparse.Namespace) -> None:
    client = CodexCliClient(dry_run=not args.execute)
    result = run_code_audit_eval_live(_config(args), client, limit=args.limit, run_name=args.run_name)
    _print_code_audit_eval_result(result)


def cmd_eval_follow_up_static(args: argparse.Namespace) -> None:
    result = run_follow_up_eval_static(_config(args), limit=args.limit)
    _print_follow_up_eval_result(result)


def cmd_eval_follow_up_replay(args: argparse.Namespace) -> None:
    result = run_follow_up_eval_replay(_config(args), run_path=args.run_path, limit=args.limit)
    _print_follow_up_eval_result(result)


def cmd_eval_follow_up_live(args: argparse.Namespace) -> None:
    client = CodexCliClient(dry_run=not args.execute)
    result = run_follow_up_eval_live(_config(args), client, limit=args.limit, run_name=args.run_name)
    _print_follow_up_eval_result(result)


def cmd_eval_merge_readiness_static(args: argparse.Namespace) -> None:
    result = run_merge_readiness_eval_static(_config(args), limit=args.limit)
    _print_merge_readiness_eval_result(result)


def cmd_eval_merge_readiness_replay(args: argparse.Namespace) -> None:
    result = run_merge_readiness_eval_replay(_config(args), run_path=args.run_path, limit=args.limit)
    _print_merge_readiness_eval_result(result)


def cmd_eval_merge_readiness_live(args: argparse.Namespace) -> None:
    client = CodexCliClient(dry_run=not args.execute)
    result = run_merge_readiness_eval_live(_config(args), client, limit=args.limit, run_name=args.run_name)
    _print_merge_readiness_eval_result(result)


def cmd_eval_failure_triage_static(args: argparse.Namespace) -> None:
    result = run_failure_triage_eval_static(_config(args), limit=args.limit)
    _print_failure_triage_eval_result(result)


def cmd_eval_failure_triage_replay(args: argparse.Namespace) -> None:
    result = run_failure_triage_eval_replay(_config(args), run_path=args.run_path, limit=args.limit)
    _print_failure_triage_eval_result(result)


def cmd_eval_failure_triage_live(args: argparse.Namespace) -> None:
    client = CodexCliClient(dry_run=not args.execute)
    result = run_failure_triage_eval_live(_config(args), client, limit=args.limit, run_name=args.run_name)
    _print_failure_triage_eval_result(result)


def _print_rows(rows: list[Any]) -> None:
    for row in rows:
        _print_row(row)


def _print_row(row: Any) -> None:
    if hasattr(row, "keys"):
        print(json.dumps({key: row[key] for key in row.keys()}, indent=2, sort_keys=True))
    else:
        print(row)


def _parse_optional_json(value: str | None) -> Any:
    if value is None:
        return None
    return json.loads(value)


def _parse_json_objects(values: list[str], flag_name: str) -> list[dict[str, Any]]:
    parsed = []
    for value in values:
        item = json.loads(value)
        if not isinstance(item, dict):
            raise ValueError(f"{flag_name} must be a JSON object")
        parsed.append(item)
    return parsed


def _print_eval_result(result: Any) -> None:
    print(json.dumps(result_to_dict(result), indent=2, sort_keys=True))
    if not result.passed:
        raise SystemExit(1)


def _print_architecture_eval_result(result: Any) -> None:
    print(json.dumps(architecture_result_to_dict(result), indent=2, sort_keys=True))
    if not result.passed:
        raise SystemExit(1)


def _print_sprint_planning_eval_result(result: Any) -> None:
    print(json.dumps(sprint_planning_result_to_dict(result), indent=2, sort_keys=True))
    if not result.passed:
        raise SystemExit(1)


def _print_worker_eval_result(result: Any) -> None:
    print(json.dumps(worker_result_to_dict(result), indent=2, sort_keys=True))
    if not result.passed:
        raise SystemExit(1)


def _print_worker_result_summary_eval_result(result: Any) -> None:
    print(json.dumps(worker_result_summary_result_to_dict(result), indent=2, sort_keys=True))
    if not result.passed:
        raise SystemExit(1)


def _print_worker_review_eval_result(result: Any) -> None:
    print(json.dumps(worker_review_result_to_dict(result), indent=2, sort_keys=True))
    if not result.passed:
        raise SystemExit(1)


def _print_code_audit_eval_result(result: Any) -> None:
    print(json.dumps(code_audit_eval_result_to_dict(result), indent=2, sort_keys=True))
    if not result.passed:
        raise SystemExit(1)


def _print_follow_up_eval_result(result: Any) -> None:
    print(json.dumps(follow_up_eval_result_to_dict(result), indent=2, sort_keys=True))
    if not result.passed:
        raise SystemExit(1)


def _print_merge_readiness_eval_result(result: Any) -> None:
    print(json.dumps(merge_readiness_eval_result_to_dict(result), indent=2, sort_keys=True))
    if not result.passed:
        raise SystemExit(1)


def _print_failure_triage_eval_result(result: Any) -> None:
    print(json.dumps(failure_triage_eval_result_to_dict(result), indent=2, sort_keys=True))
    if not result.passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
