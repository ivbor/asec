import json

from asec.cli import build_parser, cmd_code_map_scan, cmd_failure_report_create, cmd_failure_report_list
from asec.cli import cmd_failure_report_show, cmd_failure_report_triage, cmd_merge_readiness_create
from asec.cli import cmd_merge_readiness_list, cmd_merge_readiness_show, cmd_post_merge_validation_create
from asec.cli import cmd_post_merge_validation_list, cmd_post_merge_validation_show, cmd_reconciliation_propose
from asec.code_intelligence import list_code_dependency_edges, list_code_files, list_code_symbols, list_codebase_maps
from asec.failure_triage import create_failure_reports_for_merge_readiness, get_failure_report
from asec.merge_readiness import create_deterministic_merge_readiness_check, get_merge_readiness_check
from asec.models import ProjectCreate
from asec.post_merge import get_post_merge_validation
from asec.projects import create_project
from asec.sprint_tasks import get_sprint_task_candidate
from tests.test_merge_readiness import create_accepted_worker_run
from tests.test_reconciliation import sprint_plan_for_project


def test_requirements_history_cli_is_registered():
    parser = build_parser()
    args = parser.parse_args(["requirements", "history", "--project-id", "project-1"])
    assert args.project_id == "project-1"
    assert args.func.__name__ == "cmd_requirements_history"


def test_approval_and_lock_cli_are_registered():
    parser = build_parser()
    approval_args = parser.parse_args(["approval", "list", "--project-id", "project-1"])
    lock_args = parser.parse_args(["lock", "list"])
    assert approval_args.func.__name__ == "cmd_approval_list"
    assert approval_args.project_id == "project-1"
    assert lock_args.func.__name__ == "cmd_lock_list"


def test_tool_inspection_cli_is_registered():
    parser = build_parser()
    show_args = parser.parse_args(["tool", "show", "request-1"])
    list_args = parser.parse_args(["tool", "list", "--project-id", "project-1", "--task-id", "task-1"])

    assert show_args.func.__name__ == "cmd_tool_show"
    assert show_args.request_id == "request-1"
    assert list_args.func.__name__ == "cmd_tool_list"
    assert list_args.project_id == "project-1"
    assert list_args.task_id == "task-1"


def test_code_map_cli_is_registered():
    parser = build_parser()
    init_args = parser.parse_args(["code-map", "init", "--project-id", "project-1"])
    scan_args = parser.parse_args(["code-map", "scan", "map-1", "--actor", "scanner"])
    show_args = parser.parse_args(["code-map", "show", "map-1"])
    list_args = parser.parse_args(["code-map", "list", "--project-id", "project-1"])
    files_args = parser.parse_args(["code-map", "list-files", "map-1"])
    symbols_args = parser.parse_args(["code-map", "list-symbols", "map-1"])
    symbol_descriptions_args = parser.parse_args(["code-map", "list-symbol-descriptions", "map-1"])
    dependencies_args = parser.parse_args(["code-map", "list-dependencies", "map-1"])
    embed_args = parser.parse_args(["code-map", "embed", "map-1", "--actor", "embedder"])
    embeddings_args = parser.parse_args(["code-map", "list-embeddings", "map-1"])
    rule_add_args = parser.parse_args(
        ["code-map", "rule", "add", "map-1", "--type", "ignore", "--path", "vendor", "--actor", "lead"]
    )
    rule_list_args = parser.parse_args(["code-map", "rule", "list", "map-1"])

    assert init_args.func.__name__ == "cmd_code_map_init"
    assert init_args.project_id == "project-1"
    assert scan_args.func.__name__ == "cmd_code_map_scan"
    assert scan_args.map_id == "map-1"
    assert scan_args.actor == "scanner"
    assert show_args.func.__name__ == "cmd_code_map_show"
    assert show_args.map_id == "map-1"
    assert list_args.func.__name__ == "cmd_code_map_list"
    assert list_args.project_id == "project-1"
    assert files_args.func.__name__ == "cmd_code_map_list_files"
    assert files_args.map_id == "map-1"
    assert symbols_args.func.__name__ == "cmd_code_map_list_symbols"
    assert symbols_args.map_id == "map-1"
    assert symbol_descriptions_args.func.__name__ == "cmd_code_map_list_symbol_descriptions"
    assert symbol_descriptions_args.map_id == "map-1"
    assert dependencies_args.func.__name__ == "cmd_code_map_list_dependencies"
    assert dependencies_args.map_id == "map-1"
    assert embed_args.func.__name__ == "cmd_code_map_embed"
    assert embed_args.map_id == "map-1"
    assert embed_args.actor == "embedder"
    assert embeddings_args.func.__name__ == "cmd_code_map_list_embeddings"
    assert embeddings_args.map_id == "map-1"
    assert rule_add_args.func.__name__ == "cmd_code_map_rule_add"
    assert rule_add_args.map_id == "map-1"
    assert rule_add_args.type == "ignore"
    assert rule_add_args.path == "vendor"
    assert rule_add_args.actor == "lead"
    assert rule_list_args.func.__name__ == "cmd_code_map_rule_list"
    assert rule_list_args.map_id == "map-1"


def test_code_map_scan_cli_populates_map_and_prints_json(conn, config, capsys):
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "local.py").write_text("VALUE = 1\n", encoding="utf-8")
    (config.root / "pkg" / "module.py").write_text(
        "import pkg.local\n\nclass Worker:\n    pass\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("CLI Map", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    conn.commit()
    parser = build_parser()
    args = parser.parse_args(["--root", str(config.root), "code-map", "scan", map_id, "--actor", "scanner"])

    cmd_code_map_scan(args)

    output = json.loads(capsys.readouterr().out)
    assert output["codebase_map_id"] == map_id
    assert output["file_count"] == 2
    assert output["languages"] == ["python"]
    assert [file["path"] for file in list_code_files(conn, codebase_map_id=map_id)] == [
        "pkg/local.py",
        "pkg/module.py",
    ]
    assert [symbol["qualified_name"] for symbol in list_code_symbols(conn, codebase_map_id=map_id)] == [
        "VALUE",
        "Worker",
    ]
    assert [
        (edge["target"], edge["target_path"], edge["is_resolved"])
        for edge in list_code_dependency_edges(conn, codebase_map_id=map_id)
    ] == [("pkg.local", "pkg/local.py", True)]


def test_architecture_package_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "architecture",
            "package",
            "create",
            "--project-id",
            "project-1",
            "--summary",
            "Package",
            "--stack-direction",
            "Python CLI",
            "--data-model-direction",
            "SQLite",
            "--api-boundary",
            "CLI to domain modules",
            "--testing-strategy",
            "pytest",
            "--security-assumption",
            "local supervised execution",
        ]
    )
    list_args = parser.parse_args(["architecture", "package", "list", "--project-id", "project-1"])
    show_args = parser.parse_args(["architecture", "package", "show", "package-1"])
    approve_args = parser.parse_args(
        ["architecture", "package", "approve", "package-1", "--actor", "lead", "--reason", "ready"]
    )

    assert create_args.func.__name__ == "cmd_architecture_package_create"
    assert create_args.project_id == "project-1"
    assert create_args.api_boundary == ["CLI to domain modules"]
    assert create_args.security_assumption == ["local supervised execution"]
    assert list_args.func.__name__ == "cmd_architecture_package_list"
    assert list_args.project_id == "project-1"
    assert show_args.func.__name__ == "cmd_architecture_package_show"
    assert show_args.package_id == "package-1"
    assert approve_args.func.__name__ == "cmd_architecture_package_approve"
    assert approve_args.actor == "lead"
    assert approve_args.reason == "ready"


def test_architecture_adr_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "architecture",
            "adr",
            "create",
            "--project-id",
            "project-1",
            "--title",
            "Use SQLite",
            "--context",
            "Local state",
            "--decision",
            "Use SQLite",
            "--consequence",
            "Simple persistence",
            "--alternative",
            "JSON files",
            "--owner",
            "architect",
            "--status",
            "proposed",
        ]
    )
    list_args = parser.parse_args(["architecture", "adr", "list", "--project-id", "project-1"])
    show_args = parser.parse_args(["architecture", "adr", "show", "adr-1"])
    status_args = parser.parse_args(["architecture", "adr", "status", "adr-1", "approved"])

    assert create_args.func.__name__ == "cmd_architecture_adr_create"
    assert create_args.project_id == "project-1"
    assert create_args.title == "Use SQLite"
    assert create_args.alternative == ["JSON files"]
    assert list_args.func.__name__ == "cmd_architecture_adr_list"
    assert list_args.project_id == "project-1"
    assert show_args.func.__name__ == "cmd_architecture_adr_show"
    assert show_args.decision_id == "adr-1"
    assert status_args.func.__name__ == "cmd_architecture_adr_status"
    assert status_args.decision_id == "adr-1"
    assert status_args.status == "approved"


def test_architecture_review_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "architecture",
            "review",
            "create",
            "--package-id",
            "package-1",
            "--reviewer-role",
            "engineering_lead",
            "--verdict",
            "request_changes",
            "--finding",
            "Testing strategy is vague",
            "--required-change",
            "Add integration test expectations",
            "--risk",
            "Weak verification",
            "--actor",
            "lead",
        ]
    )
    list_args = parser.parse_args(["architecture", "review", "list", "--package-id", "package-1"])

    assert create_args.func.__name__ == "cmd_architecture_review_create"
    assert create_args.package_id == "package-1"
    assert create_args.reviewer_role == "engineering_lead"
    assert create_args.verdict == "request_changes"
    assert create_args.finding == ["Testing strategy is vague"]
    assert create_args.required_change == ["Add integration test expectations"]
    assert create_args.risk == ["Weak verification"]
    assert create_args.actor == "lead"
    assert list_args.func.__name__ == "cmd_architecture_review_list"
    assert list_args.package_id == "package-1"


def test_architecture_boundary_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "architecture",
            "boundary",
            "create",
            "--package-id",
            "package-1",
            "--name",
            "Platform",
            "--responsibility",
            "Control plane",
            "--owned-path",
            "asec",
            "--interface",
            "CLI",
            "--dependency",
            "pytest",
            "--risk",
            "Schema drift",
            "--actor",
            "lead",
        ]
    )
    list_args = parser.parse_args(["architecture", "boundary", "list", "--package-id", "package-1"])

    assert create_args.func.__name__ == "cmd_architecture_boundary_create"
    assert create_args.package_id == "package-1"
    assert create_args.name == "Platform"
    assert create_args.responsibility == ["Control plane"]
    assert create_args.owned_path == ["asec"]
    assert create_args.interface == ["CLI"]
    assert create_args.dependency == ["pytest"]
    assert create_args.risk == ["Schema drift"]
    assert create_args.actor == "lead"
    assert list_args.func.__name__ == "cmd_architecture_boundary_list"
    assert list_args.package_id == "package-1"


def test_sprint_plan_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
            "sprint",
            "plan",
            "create",
            "--project-id",
            "project-1",
            "--architecture-package-id",
            "package-1",
            "--architecture-revision-id",
            "revision-1",
            "--number",
            "1",
            "--goal",
            "Build sprint planning",
            "--capacity-budget",
            "one task",
            "--token-budget",
            "1000",
            "--actor",
            "planner",
        ]
    )
    list_args = parser.parse_args(["sprint", "plan", "list", "--project-id", "project-1"])
    show_args = parser.parse_args(["sprint", "plan", "show", "plan-1"])
    readiness_args = parser.parse_args(["sprint", "plan", "readiness", "plan-1"])
    approve_args = parser.parse_args(["sprint", "plan", "approve", "plan-1", "--actor", "lead", "--reason", "ok"])

    assert create_args.func.__name__ == "cmd_sprint_plan_create"
    assert create_args.project_id == "project-1"
    assert create_args.architecture_package_id == "package-1"
    assert create_args.architecture_revision_id == "revision-1"
    assert create_args.number == 1
    assert create_args.goal == "Build sprint planning"
    assert create_args.capacity_budget == "one task"
    assert create_args.token_budget == 1000
    assert create_args.actor == "planner"
    assert list_args.func.__name__ == "cmd_sprint_plan_list"
    assert list_args.project_id == "project-1"
    assert show_args.func.__name__ == "cmd_sprint_plan_show"
    assert show_args.plan_id == "plan-1"
    assert readiness_args.func.__name__ == "cmd_sprint_plan_readiness"
    assert readiness_args.plan_id == "plan-1"
    assert approve_args.func.__name__ == "cmd_sprint_plan_approve"
    assert approve_args.actor == "lead"
    assert approve_args.reason == "ok"


def test_sprint_task_cli_is_registered():
    parser = build_parser()
    add_args = parser.parse_args(
        [
            "sprint",
            "task",
            "add",
            "--sprint-plan-id",
            "plan-1",
            "--project-id",
            "project-1",
            "--title",
            "Add CLI",
            "--goal",
            "Expose sprint flow",
            "--owner-role",
            "platform",
            "--owned-path",
            "asec/cli.py",
            "--acceptance",
            "commands parse",
            "--test",
            "pytest tests/test_cli.py",
            "--team-boundary-id",
            "boundary-1",
            "--dependency",
            "plan exists",
            "--required-capability",
            "pytest",
            "--risk",
            "arg drift",
            "--actor",
            "planner",
        ]
    )
    list_args = parser.parse_args(["sprint", "task", "list", "--sprint-plan-id", "plan-1"])
    promote_args = parser.parse_args(["sprint", "task", "promote", "--sprint-plan-id", "plan-1", "--actor", "lead"])

    assert add_args.func.__name__ == "cmd_sprint_task_add"
    assert add_args.sprint_plan_id == "plan-1"
    assert add_args.project_id == "project-1"
    assert add_args.owned_path == ["asec/cli.py"]
    assert add_args.acceptance == ["commands parse"]
    assert add_args.test == ["pytest tests/test_cli.py"]
    assert add_args.team_boundary_id == "boundary-1"
    assert add_args.dependency == ["plan exists"]
    assert add_args.required_capability == ["pytest"]
    assert add_args.risk == ["arg drift"]
    assert add_args.actor == "planner"
    assert list_args.func.__name__ == "cmd_sprint_task_list"
    assert list_args.sprint_plan_id == "plan-1"
    assert promote_args.func.__name__ == "cmd_sprint_task_promote"
    assert promote_args.actor == "lead"


def test_sprint_capability_check_cli_is_registered():
    parser = build_parser()
    args = parser.parse_args(
        [
            "sprint",
            "capability-check",
            "--sprint-plan-id",
            "plan-1",
            "--waive",
            "docker",
            "--actor",
            "planner",
        ]
    )

    assert args.func.__name__ == "cmd_sprint_capability_check"
    assert args.sprint_plan_id == "plan-1"
    assert args.waive == ["docker"]
    assert args.actor == "planner"


def test_worker_cli_is_registered():
    parser = build_parser()
    run_create_args = parser.parse_args(
        [
            "worker",
            "run",
            "create",
            "--task-id",
            "task-1",
            "--plan",
            '{"summary": "do work"}',
            "--started-by",
            "worker",
            "--metadata",
            '{"mode": "manual"}',
            "--actor",
            "operator",
        ]
    )
    run_show_args = parser.parse_args(["worker", "run", "show", "run-1"])
    run_list_args = parser.parse_args(
        ["worker", "run", "list", "--project-id", "project-1", "--task-id", "task-1", "--status", "created"]
    )
    run_decide_args = parser.parse_args(
        ["worker", "run", "decide", "run-1", "--decision", "accept", "--actor", "operator", "--reason", "ok"]
    )
    result_submit_args = parser.parse_args(
        [
            "worker",
            "result",
            "submit",
            "--worker-run-id",
            "run-1",
            "--changed-file",
            "asec/workers.py",
            "--tool-request-id",
            "tool-1",
            "--test-run",
            "pytest tests/test_workers.py",
            "--test-status",
            "passed",
            "--failure",
            "none",
            "--acceptance-coverage",
            "worker output is reviewable",
            "--notes",
            "done",
            "--actor",
            "worker",
        ]
    )
    review_create_args = parser.parse_args(
        [
            "worker",
            "review",
            "create",
            "--worker-run-id",
            "run-1",
            "--verdict",
            "approve",
            "--finding",
            "scoped",
            "--required-change",
            "none",
            "--test-reviewed",
            "pytest tests/test_workers.py",
            "--architecture-alignment",
            "aligned",
            "--reviewer-role",
            "engineering_lead",
            "--actor",
            "lead",
        ]
    )
    review_list_args = parser.parse_args(["worker", "review", "list", "--worker-run-id", "run-1", "--task-id", "task-1"])

    assert run_create_args.func.__name__ == "cmd_worker_run_create"
    assert run_create_args.task_id == "task-1"
    assert run_create_args.plan == '{"summary": "do work"}'
    assert run_create_args.started_by == "worker"
    assert run_create_args.metadata == '{"mode": "manual"}'
    assert run_create_args.actor == "operator"
    assert run_show_args.func.__name__ == "cmd_worker_run_show"
    assert run_show_args.worker_run_id == "run-1"
    assert run_list_args.func.__name__ == "cmd_worker_run_list"
    assert run_list_args.project_id == "project-1"
    assert run_list_args.task_id == "task-1"
    assert run_list_args.status == "created"
    assert run_decide_args.func.__name__ == "cmd_worker_run_decide"
    assert run_decide_args.decision == "accept"
    assert result_submit_args.func.__name__ == "cmd_worker_result_submit"
    assert result_submit_args.changed_file == ["asec/workers.py"]
    assert result_submit_args.tool_request_id == ["tool-1"]
    assert result_submit_args.test_run == ["pytest tests/test_workers.py"]
    assert result_submit_args.test_status == "passed"
    assert result_submit_args.failure == ["none"]
    assert result_submit_args.acceptance_coverage == ["worker output is reviewable"]
    assert review_create_args.func.__name__ == "cmd_worker_review_create"
    assert review_create_args.verdict == "approve"
    assert review_create_args.finding == ["scoped"]
    assert review_create_args.required_change == ["none"]
    assert review_create_args.test_reviewed == ["pytest tests/test_workers.py"]
    assert review_create_args.architecture_alignment == "aligned"
    assert review_create_args.reviewer_role == "engineering_lead"
    assert review_create_args.actor == "lead"
    assert review_list_args.func.__name__ == "cmd_worker_review_list"
    assert review_list_args.worker_run_id == "run-1"
    assert review_list_args.task_id == "task-1"


def test_merge_readiness_cli_is_registered():
    parser = build_parser()
    create_args = parser.parse_args(
        [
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
    show_args = parser.parse_args(["merge-readiness", "show", "check-1"])
    list_args = parser.parse_args(
        [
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

    show_args = parser.parse_args(["--root", str(config.root), "merge-readiness", "show", check_id])
    cmd_merge_readiness_show(show_args)
    shown = json.loads(capsys.readouterr().out)
    assert shown["id"] == check_id
    assert shown["status"] == "ready"

    list_args = parser.parse_args(
        [
            "--root",
            str(config.root),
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
        ["failure", "report", "triage", "--merge-readiness-check-id", "check-1", "--actor", "lead"]
    )
    show_args = parser.parse_args(["failure", "report", "show", "report-1"])
    list_args = parser.parse_args(
        [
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

    show_args = parser.parse_args(["--root", str(config.root), "failure", "report", "show", report_id])
    cmd_failure_report_show(show_args)
    shown = json.loads(capsys.readouterr().out)
    assert shown["id"] == report_id
    assert shown["recommended_action"] == "create_reconciliation_task"

    list_args = parser.parse_args(
        [
            "--root",
            str(config.root),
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
    show_args = parser.parse_args(["post-merge", "validation", "show", "validation-1"])
    list_args = parser.parse_args(
        [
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

    show_args = parser.parse_args(["--root", str(config.root), "post-merge", "validation", "show", validation_id])
    cmd_post_merge_validation_show(show_args)
    shown = json.loads(capsys.readouterr().out)
    assert shown["id"] == validation_id
    assert shown["commit_ref"] == "abc123"

    list_args = parser.parse_args(
        [
            "--root",
            str(config.root),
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


def test_code_audit_cli_is_registered():
    parser = build_parser()
    trigger_evaluate_args = parser.parse_args(
        ["code-audit", "trigger", "evaluate", "--worker-run-id", "run-1", "--actor", "operator"]
    )
    trigger_show_args = parser.parse_args(["code-audit", "trigger", "show", "trigger-1"])
    trigger_list_args = parser.parse_args(
        ["code-audit", "trigger", "list", "--project-id", "project-1", "--status", "pending"]
    )
    report_create_args = parser.parse_args(
        [
            "code-audit",
            "report",
            "create",
            "--project-id",
            "project-1",
            "--reviewer-role",
            "engineering_lead",
            "--verdict",
            "follow_up_recommended",
            "--trigger-id",
            "trigger-1",
            "--summary",
            "audit summary",
            "--finding-json",
            '{"severity": "medium", "summary": "cleanup"}',
            "--recommendation",
            "create cleanup task",
            "--follow-up-json",
            '{"title": "Cleanup", "goal": "Clean up", "owner_role": "platform", "owned_paths": ["asec"], "acceptance_criteria": ["done"], "test_expectations": ["pytest"]}',
            "--changed-file",
            "asec/workers.py",
            "--worker-run-id",
            "run-1",
            "--notes",
            "note",
            "--actor",
            "lead",
        ]
    )
    report_show_args = parser.parse_args(["code-audit", "report", "show", "audit-1"])
    report_list_args = parser.parse_args(
        ["code-audit", "report", "list", "--project-id", "project-1", "--trigger-id", "trigger-1"]
    )
    follow_up_args = parser.parse_args(
        ["code-audit", "follow-up", "create", "--audit-id", "audit-1", "--sprint-plan-id", "plan-1"]
    )

    assert trigger_evaluate_args.func.__name__ == "cmd_code_audit_trigger_evaluate"
    assert trigger_evaluate_args.worker_run_id == "run-1"
    assert trigger_evaluate_args.actor == "operator"
    assert trigger_show_args.func.__name__ == "cmd_code_audit_trigger_show"
    assert trigger_show_args.trigger_id == "trigger-1"
    assert trigger_list_args.func.__name__ == "cmd_code_audit_trigger_list"
    assert trigger_list_args.project_id == "project-1"
    assert trigger_list_args.status == "pending"
    assert report_create_args.func.__name__ == "cmd_code_audit_report_create"
    assert report_create_args.project_id == "project-1"
    assert report_create_args.reviewer_role == "engineering_lead"
    assert report_create_args.verdict == "follow_up_recommended"
    assert report_create_args.trigger_id == "trigger-1"
    assert report_create_args.finding_json == ['{"severity": "medium", "summary": "cleanup"}']
    assert report_create_args.recommendation == ["create cleanup task"]
    assert report_create_args.changed_file == ["asec/workers.py"]
    assert report_create_args.worker_run_id == ["run-1"]
    assert report_create_args.actor == "lead"
    assert report_show_args.func.__name__ == "cmd_code_audit_report_show"
    assert report_show_args.audit_id == "audit-1"
    assert report_list_args.func.__name__ == "cmd_code_audit_report_list"
    assert report_list_args.project_id == "project-1"
    assert report_list_args.trigger_id == "trigger-1"
    assert follow_up_args.func.__name__ == "cmd_code_audit_follow_up_create"
    assert follow_up_args.audit_id == "audit-1"
    assert follow_up_args.sprint_plan_id == "plan-1"
    assert follow_up_args.actor == "engineering_lead"


def test_architecture_eval_cli_is_registered():
    parser = build_parser()
    static_args = parser.parse_args(["eval", "architecture", "static", "--limit", "1"])
    replay_args = parser.parse_args(["eval", "architecture", "replay", "--run-path", "runs/latest"])
    live_args = parser.parse_args(["eval", "architecture", "live", "--run-name", "smoke"])

    assert static_args.func.__name__ == "cmd_eval_architecture_static"
    assert static_args.limit == 1
    assert replay_args.func.__name__ == "cmd_eval_architecture_replay"
    assert replay_args.run_path == "runs/latest"
    assert live_args.func.__name__ == "cmd_eval_architecture_live"
    assert live_args.run_name == "smoke"


def test_sprint_planning_eval_cli_is_registered():
    parser = build_parser()
    static_args = parser.parse_args(["eval", "sprint-planning", "static", "--limit", "1"])
    replay_args = parser.parse_args(["eval", "sprint-planning", "replay", "--run-path", "runs/latest"])
    live_args = parser.parse_args(["eval", "sprint-planning", "live", "--run-name", "smoke"])

    assert static_args.func.__name__ == "cmd_eval_sprint_planning_static"
    assert static_args.limit == 1
    assert replay_args.func.__name__ == "cmd_eval_sprint_planning_replay"
    assert replay_args.run_path == "runs/latest"
    assert live_args.func.__name__ == "cmd_eval_sprint_planning_live"
    assert live_args.run_name == "smoke"


def test_worker_eval_cli_is_registered():
    parser = build_parser()
    static_args = parser.parse_args(["eval", "worker", "static", "--limit", "1"])
    replay_args = parser.parse_args(["eval", "worker", "replay", "--run-path", "runs/latest"])
    live_args = parser.parse_args(["eval", "worker", "live", "--run-name", "smoke"])

    assert static_args.func.__name__ == "cmd_eval_worker_static"
    assert static_args.limit == 1
    assert replay_args.func.__name__ == "cmd_eval_worker_replay"
    assert replay_args.run_path == "runs/latest"
    assert live_args.func.__name__ == "cmd_eval_worker_live"
    assert live_args.run_name == "smoke"


def test_worker_result_summary_eval_cli_is_registered():
    parser = build_parser()
    static_args = parser.parse_args(["eval", "worker-result-summary", "static", "--limit", "1"])
    replay_args = parser.parse_args(["eval", "worker-result-summary", "replay", "--run-path", "runs/latest"])
    live_args = parser.parse_args(["eval", "worker-result-summary", "live", "--run-name", "smoke"])

    assert static_args.func.__name__ == "cmd_eval_worker_result_summary_static"
    assert static_args.limit == 1
    assert replay_args.func.__name__ == "cmd_eval_worker_result_summary_replay"
    assert replay_args.run_path == "runs/latest"
    assert live_args.func.__name__ == "cmd_eval_worker_result_summary_live"
    assert live_args.run_name == "smoke"


def test_worker_review_eval_cli_is_registered():
    parser = build_parser()
    static_args = parser.parse_args(["eval", "worker-review", "static", "--limit", "1"])
    replay_args = parser.parse_args(["eval", "worker-review", "replay", "--run-path", "runs/latest"])
    live_args = parser.parse_args(["eval", "worker-review", "live", "--run-name", "smoke"])

    assert static_args.func.__name__ == "cmd_eval_worker_review_static"
    assert static_args.limit == 1
    assert replay_args.func.__name__ == "cmd_eval_worker_review_replay"
    assert replay_args.run_path == "runs/latest"
    assert live_args.func.__name__ == "cmd_eval_worker_review_live"
    assert live_args.run_name == "smoke"


def test_code_audit_eval_cli_is_registered():
    parser = build_parser()
    static_args = parser.parse_args(["eval", "code-audit", "static", "--limit", "1"])
    replay_args = parser.parse_args(["eval", "code-audit", "replay", "--run-path", "runs/latest"])
    live_args = parser.parse_args(["eval", "code-audit", "live", "--run-name", "smoke"])

    assert static_args.func.__name__ == "cmd_eval_code_audit_static"
    assert static_args.limit == 1
    assert replay_args.func.__name__ == "cmd_eval_code_audit_replay"
    assert replay_args.run_path == "runs/latest"
    assert live_args.func.__name__ == "cmd_eval_code_audit_live"
    assert live_args.run_name == "smoke"


def test_follow_up_eval_cli_is_registered():
    parser = build_parser()
    static_args = parser.parse_args(["eval", "follow-up", "static", "--limit", "1"])
    replay_args = parser.parse_args(["eval", "follow-up", "replay", "--run-path", "runs/latest"])
    live_args = parser.parse_args(["eval", "follow-up", "live", "--run-name", "smoke"])

    assert static_args.func.__name__ == "cmd_eval_follow_up_static"
    assert static_args.limit == 1
    assert replay_args.func.__name__ == "cmd_eval_follow_up_replay"
    assert replay_args.run_path == "runs/latest"
    assert live_args.func.__name__ == "cmd_eval_follow_up_live"
    assert live_args.run_name == "smoke"


def test_merge_readiness_eval_cli_is_registered():
    parser = build_parser()
    static_args = parser.parse_args(["eval", "merge-readiness", "static", "--limit", "1"])
    replay_args = parser.parse_args(["eval", "merge-readiness", "replay", "--run-path", "runs/latest"])
    live_args = parser.parse_args(["eval", "merge-readiness", "live", "--run-name", "smoke"])

    assert static_args.func.__name__ == "cmd_eval_merge_readiness_static"
    assert static_args.limit == 1
    assert replay_args.func.__name__ == "cmd_eval_merge_readiness_replay"
    assert replay_args.run_path == "runs/latest"
    assert live_args.func.__name__ == "cmd_eval_merge_readiness_live"
    assert live_args.run_name == "smoke"


def test_failure_triage_eval_cli_is_registered():
    parser = build_parser()
    static_args = parser.parse_args(["eval", "failure-triage", "static", "--limit", "1"])
    replay_args = parser.parse_args(["eval", "failure-triage", "replay", "--run-path", "runs/latest"])
    live_args = parser.parse_args(["eval", "failure-triage", "live", "--run-name", "smoke"])

    assert static_args.func.__name__ == "cmd_eval_failure_triage_static"
    assert static_args.limit == 1
    assert replay_args.func.__name__ == "cmd_eval_failure_triage_replay"
    assert replay_args.run_path == "runs/latest"
    assert live_args.func.__name__ == "cmd_eval_failure_triage_live"
    assert live_args.run_name == "smoke"
