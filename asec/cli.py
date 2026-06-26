from __future__ import annotations

import argparse
import json
import sys
from pathlib import Path
from typing import Any

from .audit import list_events
from .capabilities import list_capabilities, upsert_capability
from .config import Config
from .db import connect, init_db, transaction
from .evals.pm_runner import result_to_dict, run_live, run_replay, run_static
from .model_clients.codex_cli import CodexCliClient
from .models import ProjectCreate, TaskCreate, ToolRequestCreate
from .models import InterviewTurnCreate, RequirementsUpdate
from .pm import answer_interview_turn, ask_next_questions, create_interview_turn, list_interview_turns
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
from .states import transition_task
from .tasks import create_task, get_task
from .tools.executor import approve_tool_request, create_tool_request, run_tool_request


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

    audit = sub.add_parser("audit")
    audit_sub = audit.add_subparsers()
    audit_show = audit_sub.add_parser("show")
    audit_show.add_argument("--limit", type=int, default=20)
    audit_show.set_defaults(func=cmd_audit_show)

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


def cmd_audit_show(args: argparse.Namespace) -> None:
    _, conn = _conn(args)
    with conn:
        _print_rows(list_events(conn, args.limit))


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


def _print_rows(rows: list[Any]) -> None:
    for row in rows:
        _print_row(row)


def _print_row(row: Any) -> None:
    if hasattr(row, "keys"):
        print(json.dumps({key: row[key] for key in row.keys()}, indent=2, sort_keys=True))
    else:
        print(row)


def _print_eval_result(result: Any) -> None:
    print(json.dumps(result_to_dict(result), indent=2, sort_keys=True))
    if not result.passed:
        raise SystemExit(1)


if __name__ == "__main__":
    main()
