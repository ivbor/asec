import json

from asec.cli import build_parser
from asec.interfaces.cli.review import (
    cmd_failure_report_create,
    cmd_failure_report_list,
    cmd_failure_report_show,
    cmd_failure_report_triage,
    cmd_merge_readiness_create,
    cmd_merge_readiness_list,
    cmd_merge_readiness_show,
    cmd_post_merge_validation_create,
    cmd_post_merge_validation_list,
    cmd_post_merge_validation_show,
    cmd_product_validation_collect,
    cmd_reconciliation_propose,
)
from asec.policies import product_mvp_scenarios, scenario_task
from asec.planning.sprint_tasks import get_sprint_task_candidate
from asec.review.failure_triage import create_failure_reports_for_merge_readiness, get_failure_report
from asec.review.merge_readiness import create_deterministic_merge_readiness_check, get_merge_readiness_check
from asec.review.post_merge import get_post_merge_validation
from asec.worker.models import WorkerResultCreate, WorkerRunCreate
from asec.worker.workers import create_worker_run, submit_worker_result
from tests.review.test_merge_readiness import create_accepted_worker_run
from tests.review.test_reconciliation import sprint_plan_for_project
from tests.worker.test_workers import create_ready_task_with_context


def test_merge_readiness_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "debug",
            "merge-readiness",
            "create",
            "--worker-run-id",
            "run-1",
            "--engineering-review-id",
            "review-1",
            "--operator-decision-id",
            "approval-1",
            "--conflict-path",
            "asec/workers.py",
            "--actor",
            "lead",
        ]
    )
    show_args = parser.parse_args( ["debug", "merge-readiness", "show", "check-1"])
    list_args = parser.parse_args(
        [
            "debug",
            "merge-readiness",
            "list",
            "--project-id",
            "project-1",
            "--task-id",
            "task-1",
            "--worker-run-id",
            "run-1",
            "--status",
            "ready",
        ]
    )

    assert create_args.func.__name__ == "cmd_merge_readiness_create"
    assert create_args.worker_run_id == "run-1"
    assert create_args.engineering_review_id == "review-1"
    assert create_args.operator_decision_id == "approval-1"
    assert create_args.conflict_path == ["asec/workers.py"]
    assert create_args.actor == "lead"
    assert show_args.func.__name__ == "cmd_merge_readiness_show"
    assert show_args.check_id == "check-1"
    assert list_args.func.__name__ == "cmd_merge_readiness_list"
    assert list_args.project_id == "project-1"
    assert list_args.task_id == "task-1"
    assert list_args.worker_run_id == "run-1"
    assert list_args.status == "ready"


def test_merge_readiness_cli_creates_shows_and_lists_check(conn, config, capsys):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    conn.commit()
    parser = build_parser()

    create_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "merge-readiness",
            "create",
            "--worker-run-id",
            run_id,
            "--engineering-review-id",
            review_id,
            "--operator-decision-id",
            approval_id,
            "--actor",
            "lead",
        ]
    )
    cmd_merge_readiness_create(create_args)
    check_id = capsys.readouterr().out.strip()

    check = get_merge_readiness_check(conn, check_id)
    assert check["project_id"] == project_id
    assert check["task_id"] == task_id
    assert check["worker_run_id"] == run_id
    assert check["status"] == "ready"

    show_args = parser.parse_args(["--root", str(config.root), "debug", "merge-readiness", "show", check_id])
    cmd_merge_readiness_show(show_args)
    shown = json.loads(capsys.readouterr().out)
    assert shown["id"] == check_id
    assert shown["status"] == "ready"

    list_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "merge-readiness",
            "list",
            "--project-id",
            project_id,
            "--task-id",
            task_id,
            "--worker-run-id",
            run_id,
            "--status",
            "ready",
        ]
    )
    cmd_merge_readiness_list(list_args)
    listed = json.loads(capsys.readouterr().out)
    assert [item["id"] for item in listed] == [check_id]


def test_failure_report_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "debug",
            "failure",
            "report",
            "create",
            "--project-id",
            "project-1",
            "--task-id",
            "task-1",
            "--source-type",
            "merge",
            "--failure-class",
            "merge_conflict",
            "--severity",
            "high",
            "--summary",
            "conflict",
            "--recommended-action",
            "create_reconciliation_task",
            "--worker-run-id",
            "run-1",
            "--merge-readiness-check-id",
            "check-1",
            "--root-cause",
            "same file",
            "--evidence-ref",
            "merge_readiness_check:check-1",
            "--operator-attention",
            "review conflict",
            "--metadata",
            '{"conflict_paths": ["asec/cli.py"]}',
            "--status",
            "open",
            "--actor",
            "lead",
        ]
    )
    triage_args = parser.parse_args(
         ["debug", "failure", "report", "triage", "--merge-readiness-check-id", "check-1", "--actor", "lead"]
    )
    show_args = parser.parse_args( ["debug", "failure", "report", "show", "report-1"])
    list_args = parser.parse_args(
        [
            "debug",
            "failure",
            "report",
            "list",
            "--project-id",
            "project-1",
            "--task-id",
            "task-1",
            "--worker-run-id",
            "run-1",
            "--merge-readiness-check-id",
            "check-1",
            "--failure-class",
            "merge_conflict",
            "--status",
            "open",
        ]
    )

    assert create_args.func.__name__ == "cmd_failure_report_create"
    assert create_args.project_id == "project-1"
    assert create_args.task_id == "task-1"
    assert create_args.source_type == "merge"
    assert create_args.failure_class == "merge_conflict"
    assert create_args.severity == "high"
    assert create_args.summary == "conflict"
    assert create_args.recommended_action == "create_reconciliation_task"
    assert create_args.worker_run_id == "run-1"
    assert create_args.merge_readiness_check_id == "check-1"
    assert create_args.root_cause == "same file"
    assert create_args.evidence_ref == ["merge_readiness_check:check-1"]
    assert create_args.operator_attention == ["review conflict"]
    assert create_args.metadata == '{"conflict_paths": ["asec/cli.py"]}'
    assert create_args.status == "open"
    assert create_args.actor == "lead"
    assert triage_args.func.__name__ == "cmd_failure_report_triage"
    assert triage_args.merge_readiness_check_id == "check-1"
    assert triage_args.actor == "lead"
    assert show_args.func.__name__ == "cmd_failure_report_show"
    assert show_args.report_id == "report-1"
    assert list_args.func.__name__ == "cmd_failure_report_list"
    assert list_args.project_id == "project-1"
    assert list_args.task_id == "task-1"
    assert list_args.worker_run_id == "run-1"
    assert list_args.merge_readiness_check_id == "check-1"
    assert list_args.failure_class == "merge_conflict"
    assert list_args.status == "open"


def test_failure_report_cli_creates_shows_and_lists_report(conn, config, capsys):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
        conflict_paths=["pkg/module.py"],
    )
    conn.commit()
    parser = build_parser()

    create_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "failure",
            "report",
            "create",
            "--project-id",
            project_id,
            "--task-id",
            task_id,
            "--source-type",
            "merge",
            "--failure-class",
            "merge_conflict",
            "--severity",
            "high",
            "--summary",
            "Merge readiness found a conflict.",
            "--recommended-action",
            "create_reconciliation_task",
            "--worker-run-id",
            run_id,
            "--merge-readiness-check-id",
            check_id,
            "--root-cause",
            "pkg/module.py",
            "--evidence-ref",
            f"merge_readiness_check:{check_id}",
            "--operator-attention",
            "Review conflict before reconciliation.",
            "--metadata",
            '{"conflict_paths": ["pkg/module.py"]}',
            "--actor",
            "lead",
        ]
    )
    cmd_failure_report_create(create_args)
    report_id = capsys.readouterr().out.strip()

    report = get_failure_report(conn, report_id)
    assert report["project_id"] == project_id
    assert report["task_id"] == task_id
    assert report["worker_run_id"] == run_id
    assert report["merge_readiness_check_id"] == check_id
    assert report["failure_class"] == "merge_conflict"
    assert report["metadata"] == {"conflict_paths": ["pkg/module.py"]}

    show_args = parser.parse_args(["--root", str(config.root), "debug", "failure", "report", "show", report_id])
    cmd_failure_report_show(show_args)
    shown = json.loads(capsys.readouterr().out)
    assert shown["id"] == report_id
    assert shown["recommended_action"] == "create_reconciliation_task"

    list_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "failure",
            "report",
            "list",
            "--merge-readiness-check-id",
            check_id,
            "--failure-class",
            "merge_conflict",
            "--status",
            "open",
        ]
    )
    cmd_failure_report_list(list_args)
    listed = json.loads(capsys.readouterr().out)
    assert [item["id"] for item in listed] == [report_id]


def test_failure_report_cli_triages_merge_readiness_check(conn, config, capsys):
    _, _, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
        conflict_paths=["pkg/module.py"],
    )
    conn.commit()
    parser = build_parser()
    args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "failure",
            "report",
            "triage",
            "--merge-readiness-check-id",
            check_id,
            "--actor",
            "lead",
        ]
    )

    cmd_failure_report_triage(args)

    report_ids = json.loads(capsys.readouterr().out)
    assert len(report_ids) == 1
    report = get_failure_report(conn, report_ids[0])
    assert report["merge_readiness_check_id"] == check_id
    assert report["failure_class"] == "merge_conflict"
    assert report["recommended_action"] == "create_reconciliation_task"


def test_reconciliation_cli_is_registered():
    parser = build_parser()
    args = parser.parse_args(
        [
            "debug",
            "reconciliation",
            "propose",
            "--failure-report-id",
            "report-1",
            "--sprint-plan-id",
            "plan-1",
            "--actor",
            "lead",
        ]
    )

    assert args.func.__name__ == "cmd_reconciliation_propose"
    assert args.failure_report_id == "report-1"
    assert args.sprint_plan_id == "plan-1"
    assert args.actor == "lead"


def test_reconciliation_cli_proposes_draft_task_candidate(conn, config, capsys):
    project_id, _, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
        conflict_paths=["pkg/module.py"],
    )
    failure_report_id = create_failure_reports_for_merge_readiness(
        conn,
        config,
        merge_readiness_check_id=check_id,
    )[0]
    conn.commit()
    parser = build_parser()
    args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "reconciliation",
            "propose",
            "--failure-report-id",
            failure_report_id,
            "--sprint-plan-id",
            sprint_plan_id,
            "--actor",
            "lead",
        ]
    )

    cmd_reconciliation_propose(args)

    candidate_id = capsys.readouterr().out.strip()
    candidate = get_sprint_task_candidate(conn, candidate_id)
    assert candidate["project_id"] == project_id
    assert candidate["sprint_plan_id"] == sprint_plan_id
    assert candidate["status"] == "draft"
    assert json.loads(candidate["owned_paths"]) == ["pkg/module.py"]
    assert f"source_failure_report:{failure_report_id}" in json.loads(candidate["dependencies"])


def test_post_merge_validation_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "debug",
            "post-merge",
            "validation",
            "create",
            "--merge-readiness-check-id",
            "check-1",
            "--status",
            "passed",
            "--command-run",
            "pytest",
            "--artifact-ref",
            "artifact:test-log",
            "--commit-ref",
            "abc123",
            "--follow-up-recommendation",
            "none",
            "--metadata",
            '{"merge_target": "main"}',
            "--actor",
            "operator",
        ]
    )
    show_args = parser.parse_args( ["debug", "post-merge", "validation", "show", "validation-1"])
    list_args = parser.parse_args(
        [
            "debug",
            "post-merge",
            "validation",
            "list",
            "--project-id",
            "project-1",
            "--task-id",
            "task-1",
            "--worker-run-id",
            "run-1",
            "--merge-readiness-check-id",
            "check-1",
            "--status",
            "passed",
        ]
    )

    assert create_args.func.__name__ == "cmd_post_merge_validation_create"
    assert create_args.merge_readiness_check_id == "check-1"
    assert create_args.status == "passed"
    assert create_args.command_run == ["pytest"]
    assert create_args.artifact_ref == ["artifact:test-log"]
    assert create_args.commit_ref == "abc123"
    assert create_args.follow_up_recommendation == "none"
    assert create_args.metadata == '{"merge_target": "main"}'
    assert create_args.actor == "operator"
    assert show_args.func.__name__ == "cmd_post_merge_validation_show"
    assert show_args.validation_id == "validation-1"
    assert list_args.func.__name__ == "cmd_post_merge_validation_list"
    assert list_args.project_id == "project-1"
    assert list_args.task_id == "task-1"
    assert list_args.worker_run_id == "run-1"
    assert list_args.merge_readiness_check_id == "check-1"
    assert list_args.status == "passed"


def test_post_merge_validation_cli_creates_shows_and_lists_validation(conn, config, capsys):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
    )
    conn.commit()
    parser = build_parser()

    create_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "post-merge",
            "validation",
            "create",
            "--merge-readiness-check-id",
            check_id,
            "--status",
            "passed",
            "--command-run",
            "pytest tests/test_post_merge.py",
            "--artifact-ref",
            "artifact:test-log",
            "--commit-ref",
            "abc123",
            "--metadata",
            '{"merge_target": "main"}',
            "--actor",
            "operator",
        ]
    )
    cmd_post_merge_validation_create(create_args)
    validation_id = capsys.readouterr().out.strip()

    validation = get_post_merge_validation(conn, validation_id)
    assert validation["project_id"] == project_id
    assert validation["task_id"] == task_id
    assert validation["worker_run_id"] == run_id
    assert validation["merge_readiness_check_id"] == check_id
    assert validation["status"] == "passed"
    assert validation["commands_run"] == ["pytest tests/test_post_merge.py"]
    assert validation["artifact_refs"] == ["artifact:test-log"]
    assert validation["metadata"] == {"merge_target": "main"}

    show_args = parser.parse_args(["--root", str(config.root), "debug", "post-merge", "validation", "show", validation_id])
    cmd_post_merge_validation_show(show_args)
    shown = json.loads(capsys.readouterr().out)
    assert shown["id"] == validation_id
    assert shown["commit_ref"] == "abc123"

    list_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "post-merge",
            "validation",
            "list",
            "--project-id",
            project_id,
            "--task-id",
            task_id,
            "--worker-run-id",
            run_id,
            "--merge-readiness-check-id",
            check_id,
            "--status",
            "passed",
        ]
    )
    cmd_post_merge_validation_list(list_args)
    listed = json.loads(capsys.readouterr().out)
    assert [item["id"] for item in listed] == [validation_id]


def test_product_validation_cli_is_registered():
    parser = build_parser()
    collect_args = parser.parse_args(
        [
            "debug",
            "product-validation",
            "collect",
            "--project-id",
            "project-1",
        ]
    )
    run_args = parser.parse_args(
        [
            "debug",
            "product-validation",
            "run",
            "--repo-path",
            "/tmp/repo",
            "--project-id",
            "project-1",
            "--owned-path",
            "src",
            "--actor",
            "validator",
            "--model-sandbox",
            "read-only",
            "--model",
            "gpt-5-codex",
            "--model-timeout-seconds",
            "12",
            "--max-edits",
            "4",
            "--allow-direct-edits",
            "--execute-planning-models",
            "--pm-answers-file",
            "/tmp/pm-answers.json",
            "--approve-requirements",
            "--isolate-worktrees",
        ]
    )

    assert collect_args.func.__name__ == "cmd_product_validation_collect"
    assert collect_args.project_id == "project-1"
    assert run_args.func.__name__ == "cmd_product_validation_run"
    assert run_args.repo_path == "/tmp/repo"
    assert run_args.project_id == "project-1"
    assert run_args.owned_path == ["src"]
    assert run_args.actor == "validator"
    assert run_args.model_sandbox == "read-only"
    assert run_args.model == "gpt-5-codex"
    assert run_args.model_timeout_seconds == 12
    assert run_args.max_edits == 4
    assert run_args.allow_direct_edits is True
    assert run_args.execute_planning_models is True
    assert run_args.pm_answers_file == "/tmp/pm-answers.json"
    assert run_args.approve_requirements is True
    assert run_args.isolate_worktrees is True


def test_product_validation_cli_collects_persisted_scenario_results(conn, config, capsys):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    scenario = product_mvp_scenarios()[0]
    run_id = create_worker_run(
        conn,
        config,
        WorkerRunCreate(task_id=task_id, metadata=scenario_task(scenario)["metadata"]),
        actor="worker",
    )
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            changed_files=["pkg/module.py"],
            tests_run=["pytest tests/test_module.py"],
            test_status="passed",
            acceptance_criteria_coverage=["module behavior preserved"],
        ),
        actor="worker",
    )
    conn.commit()
    parser = build_parser()
    args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
            "product-validation",
            "collect",
            "--project-id",
            project_id,
        ]
    )

    cmd_product_validation_collect(args)

    collected = json.loads(capsys.readouterr().out)
    by_id = {result["scenario_id"]: result for result in collected["results"]}
    assert collected["satisfied"] is False
    assert by_id["refactor_large_module"]["satisfied"] is True
    assert by_id["small_feature_slice"]["missing_observables"] == [
        "changed_files",
        "tests_run",
        "acceptance_criteria_coverage",
    ]
