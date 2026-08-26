from asec.cli import build_parser


def test_control_plane_queue_cli_is_registered():
    parser = build_parser()

    args = parser.parse_args(["debug", "queue", "show", "--project-id", "project-1", "--limit", "7"])

    assert args.func.__name__ == "cmd_queue_show"
    assert args.project_id == "project-1"
    assert args.limit == 7


def test_control_plane_unblock_async_job_retry_cli_is_registered():
    parser = build_parser()

    args = parser.parse_args(["debug", "unblock", "async-job", "retry", "job-1", "--actor", "operator"])

    assert args.func.__name__ == "cmd_unblock_async_job_retry"
    assert args.job_id == "job-1"
    assert args.actor == "operator"


def test_control_plane_unblock_async_job_abandon_cli_is_registered():
    parser = build_parser()

    args = parser.parse_args(
        ["debug", "unblock", "async-job", "abandon", "job-1", "--reason", "stale", "--actor", "operator"]
    )

    assert args.func.__name__ == "cmd_unblock_async_job_abandon"
    assert args.job_id == "job-1"
    assert args.reason == "stale"
    assert args.actor == "operator"


def test_control_plane_unblock_async_job_recover_cli_is_registered():
    parser = build_parser()

    args = parser.parse_args(
        ["debug", "unblock", "async-job", "recover", "job-1", "--reason", "restart", "--actor", "operator"]
    )

    assert args.func.__name__ == "cmd_unblock_async_job_recover"
    assert args.job_id == "job-1"
    assert args.reason == "restart"
    assert args.actor == "operator"


def test_control_plane_unblock_worker_run_safe_decide_cli_is_registered():
    parser = build_parser()

    args = parser.parse_args(["debug", "unblock", "worker-run", "safe-decide", "run-1", "--actor", "autonomy"])

    assert args.func.__name__ == "cmd_unblock_worker_run_safe_decide"
    assert args.worker_run_id == "run-1"
    assert args.actor == "autonomy"


def test_control_plane_unblock_worker_team_apply_review_cli_is_registered():
    parser = build_parser()

    args = parser.parse_args(
        ["debug", "unblock", "worker-team", "apply-review", "team-1", "--decision", "retry_some"]
    )

    assert args.func.__name__ == "cmd_unblock_worker_team_apply_review"
    assert args.worker_team_id == "team-1"
    assert args.decision == "retry_some"
