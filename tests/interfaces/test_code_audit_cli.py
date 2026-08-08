from asec.cli import build_parser


def test_code_audit_cli_is_registered():
    parser = build_parser()
    trigger_evaluate_args = parser.parse_args(
         ["debug", "code-audit", "trigger", "evaluate", "--worker-run-id", "run-1", "--actor", "operator"]
    )
    trigger_show_args = parser.parse_args( ["debug", "code-audit", "trigger", "show", "trigger-1"])
    trigger_list_args = parser.parse_args(
         ["debug", "code-audit", "trigger", "list", "--project-id", "project-1", "--status", "pending"]
    )
    report_create_args = parser.parse_args(
        [
            "debug",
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
    report_show_args = parser.parse_args( ["debug", "code-audit", "report", "show", "audit-1"])
    report_list_args = parser.parse_args(
         ["debug", "code-audit", "report", "list", "--project-id", "project-1", "--trigger-id", "trigger-1"]
    )
    follow_up_args = parser.parse_args(
         ["debug", "code-audit", "follow-up", "create", "--audit-id", "audit-1", "--sprint-plan-id", "plan-1"]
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
