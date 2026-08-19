from asec.cli import build_parser


def test_tool_inspection_cli_is_registered():
    parser = build_parser()
    request_args = parser.parse_args(
        [
            "debug",
            "tool",
            "request",
            "--tool-name",
            "dry_run",
            "--agent",
            "worker",
            "--working-directory",
            ".",
            "--project-id",
            "project-1",
            "--task-id",
            "task-1",
            "--arguments",
            '{"ok": true}',
        ]
    )
    approve_args = parser.parse_args( ["debug", "tool", "approve", "request-1"])
    run_args = parser.parse_args( ["debug", "tool", "run", "request-1"])
    show_args = parser.parse_args( ["debug", "tool", "show", "request-1"])
    list_args = parser.parse_args( ["debug", "tool", "list", "--project-id", "project-1", "--task-id", "task-1"])
    allowlist_list_args = parser.parse_args(
        ["debug", "tool", "allowlist", "list", "--project-id", "project-1", "--status", "requested"]
    )
    allowlist_approve_args = parser.parse_args(
        ["debug", "tool", "allowlist", "approve", "allowlist-request-1", "--actor", "operator"]
    )
    allowlist_reject_args = parser.parse_args(
        ["debug", "tool", "allowlist", "reject", "allowlist-request-1", "--actor", "operator"]
    )

    assert request_args.func.__name__ == "cmd_tool_request"
    assert request_args.tool_name == "dry_run"
    assert request_args.agent == "worker"
    assert request_args.working_directory == "."
    assert request_args.project_id == "project-1"
    assert request_args.task_id == "task-1"
    assert request_args.arguments == '{"ok": true}'
    assert approve_args.func.__name__ == "cmd_tool_approve"
    assert approve_args.request_id == "request-1"
    assert run_args.func.__name__ == "cmd_tool_run"
    assert run_args.request_id == "request-1"
    assert show_args.func.__name__ == "cmd_tool_show"
    assert show_args.request_id == "request-1"
    assert list_args.func.__name__ == "cmd_tool_list"
    assert list_args.project_id == "project-1"
    assert list_args.task_id == "task-1"
    assert allowlist_list_args.func.__name__ == "cmd_tool_allowlist_list"
    assert allowlist_list_args.project_id == "project-1"
    assert allowlist_list_args.status == "requested"
    assert allowlist_approve_args.func.__name__ == "cmd_tool_allowlist_approve"
    assert allowlist_approve_args.request_id == "allowlist-request-1"
    assert allowlist_reject_args.func.__name__ == "cmd_tool_allowlist_reject"
    assert allowlist_reject_args.request_id == "allowlist-request-1"
