from asec.cli import build_parser


def test_server_cli_is_registered():
    parser = build_parser()
    tick_args = parser.parse_args(
        [
            "server",
            "tick",
            "--project-id",
            "project-1",
            "--actor",
            "orchestrator",
            "--dispatch-workers",
            "--execute-model",
            "--model-sandbox",
            "danger-full-access",
            "--max-workers",
            "2",
            "--max-tool-rounds",
            "4",
            "--model-timeout-seconds",
            "17",
            "--no-worktree-isolation",
        ]
    )
    run_args = parser.parse_args(
        [
            "server",
            "run",
            "--project-id",
            "project-1",
            "--interval",
            "0.25",
            "--max-ticks",
            "3",
            "--dispatch-workers",
            "--model-sandbox",
            "workspace-write",
            "--max-workers",
            "2",
            "--model-timeout-seconds",
            "18",
        ]
    )
    status_args = parser.parse_args(["server", "status", "--project-id", "project-1"])

    assert tick_args.func.__name__ == "cmd_server_tick"
    assert tick_args.project_id == "project-1"
    assert tick_args.dispatch_workers is True
    assert tick_args.execute_model is True
    assert tick_args.model_sandbox == "danger-full-access"
    assert tick_args.max_workers == 2
    assert tick_args.max_tool_rounds == 4
    assert tick_args.model_timeout_seconds == 17
    assert tick_args.no_worktree_isolation is True
    assert run_args.func.__name__ == "cmd_server_run"
    assert run_args.interval == 0.25
    assert run_args.max_ticks == 3
    assert run_args.execute_model is False
    assert run_args.model_sandbox == "workspace-write"
    assert run_args.model_timeout_seconds == 18
    assert run_args.no_worktree_isolation is False
    assert status_args.func.__name__ == "cmd_server_status"
    assert status_args.project_id == "project-1"


def test_server_cli_rejects_permissive_model_sandbox_without_worktree_isolation():
    parser = build_parser()
    args = parser.parse_args(
        [
            "server",
            "tick",
            "--dispatch-workers",
            "--execute-model",
            "--model-sandbox",
            "danger-full-access",
            "--no-worktree-isolation",
        ]
    )

    try:
        args.func(args)
    except SystemExit as exc:
        assert "worktree isolation" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_server_cli_rejects_permissive_model_sandbox_without_execute_model_flag():
    parser = build_parser()
    args = parser.parse_args(
        [
            "server",
            "tick",
            "--dispatch-workers",
            "--model-sandbox",
            "danger-full-access",
            "--no-worktree-isolation",
        ]
    )

    try:
        args.func(args)
    except SystemExit as exc:
        assert "worktree isolation" in str(exc)
    else:
        raise AssertionError("expected SystemExit")
