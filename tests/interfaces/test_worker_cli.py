import asyncio

from asec.cli import build_parser


def test_worker_cli_is_registered():
    parser = build_parser()
    run_create_args = parser.parse_args(
        [
            "debug",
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
    run_show_args = parser.parse_args( ["debug", "worker", "run", "show", "run-1"])
    run_list_args = parser.parse_args(
         ["debug", "worker", "run", "list", "--project-id", "project-1", "--task-id", "task-1", "--status", "created"]
    )
    run_execute_args = parser.parse_args(
        [
            "debug",
            "worker",
            "run",
            "execute",
            "--task-id",
            "task-1",
            "--plan",
            '{"summary": "do work"}',
            "--started-by",
            "worker",
            "--metadata",
            '{"mode": "model_execute"}',
            "--actor",
            "worker",
            "--execute",
            "--sandbox",
            "workspace-write",
            "--model",
            "gpt-5-codex",
            "--worktree-isolation",
            "--worktree-base-ref",
            "HEAD",
            "--max-tool-rounds",
            "4",
            "--model-timeout-seconds",
            "15",
            "--allow-direct-edits",
        ]
    )
    run_decide_args = parser.parse_args(
         ["debug", "worker", "run", "decide", "run-1", "--decision", "accept", "--actor", "operator", "--reason", "ok"]
    )
    result_submit_args = parser.parse_args(
        [
            "debug",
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
            "--blocker-report",
            '{"blocker_type": "missing_owned_path", "suggested_task_candidate": {"title": "repair"}}',
            "--actor",
            "worker",
        ]
    )
    blocker_propose_args = parser.parse_args(
        [
            "debug",
            "worker",
            "blocker",
            "propose-follow-up",
            "--worker-run-id",
            "run-1",
            "--sprint-plan-id",
            "plan-1",
            "--actor",
            "lead",
        ]
    )
    review_create_args = parser.parse_args(
        [
            "debug",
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
    review_list_args = parser.parse_args( ["debug", "worker", "review", "list", "--worker-run-id", "run-1", "--task-id", "task-1"])
    dispatch_run_args = parser.parse_args(
        [
            "debug",
            "worker",
            "dispatch",
            "run",
            "--task-id",
            "task-1",
            "--task-id",
            "task-2",
            "--max-workers",
            "2",
            "--plan",
            '{"summary": "parallel pass"}',
            "--metadata",
            '{"mode": "parallel_dispatch"}',
            "--actor",
            "dispatcher",
            "--execute",
            "--sandbox",
            "workspace-write",
            "--model",
            "codex-mini-latest",
            "--no-worktree-isolation",
            "--worktree-base-ref",
            "HEAD",
            "--max-tool-rounds",
            "5",
            "--model-timeout-seconds",
            "16",
            "--allow-direct-edits",
        ]
    )
    dispatch_show_args = parser.parse_args( ["debug", "worker", "dispatch", "show", "sprint-run-1"])
    dispatch_list_args = parser.parse_args(
        [
            "debug",
            "worker",
            "dispatch",
            "list",
            "--project-id",
            "project-1",
            "--sprint-plan-id",
            "plan-1",
            "--status",
            "completed",
        ]
    )
    team_show_args = parser.parse_args( ["debug", "worker", "team", "show", "team-1"])
    team_list_args = parser.parse_args(
         ["debug", "worker", "team", "list", "--project-id", "project-1", "--task-id", "task-1", "--status", "running"]
    )
    team_tasks_args = parser.parse_args( ["debug", "worker", "team", "tasks", "team-1", "--status", "pending"])
    team_task_show_args = parser.parse_args( ["debug", "worker", "team", "task", "show", "team-task-1"])
    team_review_show_args = parser.parse_args(["debug", "worker", "team", "review", "show", "team-1"])
    team_review_list_args = parser.parse_args(
        [
            "debug",
            "worker",
            "team",
            "review",
            "list",
            "--project-id",
            "project-1",
            "--task-id",
            "task-1",
            "--status",
            "failed",
            "--decision",
            "retry_all",
            "--pending-only",
        ]
    )
    team_review_apply_args = parser.parse_args(
        ["debug", "worker", "team", "review", "apply", "team-1", "--decision", "retry_some", "--actor", "operator"]
    )
    team_task_complete_args = parser.parse_args(
        [
            "debug",
            "worker",
            "team",
            "task",
            "complete",
            "team-task-1",
            "--status",
            "blocked",
            "--worker-subloop-id",
            "subloop-1",
            "--result-ref",
            "artifact-1",
            "--blocker",
            "needs scope",
            "--actor",
            "lead",
        ]
    )
    path_expansion_show_args = parser.parse_args( ["debug", "worker", "path-expansion", "show", "expansion-1"])
    path_expansion_list_args = parser.parse_args(
        [
            "debug",
            "worker",
            "path-expansion",
            "list",
            "--project-id",
            "project-1",
            "--task-id",
            "task-1",
            "--worker-run-id",
            "run-1",
            "--status",
            "approved",
        ]
    )
    path_expansion_revoke_args = parser.parse_args(
        [
            "debug",
            "worker",
            "path-expansion",
            "revoke",
            "expansion-1",
            "--reason",
            "scope no longer needed",
            "--actor",
            "operator",
        ]
    )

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
    assert run_execute_args.func.__name__ == "cmd_worker_run_execute"
    assert run_execute_args.task_id == "task-1"
    assert run_execute_args.plan == '{"summary": "do work"}'
    assert run_execute_args.started_by == "worker"
    assert run_execute_args.metadata == '{"mode": "model_execute"}'
    assert run_execute_args.actor == "worker"
    assert run_execute_args.execute is True
    assert run_execute_args.sandbox == "workspace-write"
    assert run_execute_args.model == "gpt-5-codex"
    assert run_execute_args.worktree_isolation is True
    assert run_execute_args.worktree_base_ref == "HEAD"
    assert run_execute_args.max_tool_rounds == 4
    assert run_execute_args.model_timeout_seconds == 15
    assert run_execute_args.allow_direct_edits is True
    assert run_decide_args.func.__name__ == "cmd_worker_run_decide"
    assert run_decide_args.decision == "accept"
    assert result_submit_args.func.__name__ == "cmd_worker_result_submit"
    assert result_submit_args.changed_file == ["asec/workers.py"]
    assert result_submit_args.tool_request_id == ["tool-1"]
    assert result_submit_args.test_run == ["pytest tests/test_workers.py"]
    assert result_submit_args.test_status == "passed"
    assert result_submit_args.failure == ["none"]
    assert result_submit_args.acceptance_coverage == ["worker output is reviewable"]
    assert result_submit_args.blocker_report == (
        '{"blocker_type": "missing_owned_path", "suggested_task_candidate": {"title": "repair"}}'
    )
    assert blocker_propose_args.func.__name__ == "cmd_worker_blocker_propose_follow_up"
    assert blocker_propose_args.worker_run_id == "run-1"
    assert blocker_propose_args.sprint_plan_id == "plan-1"
    assert blocker_propose_args.actor == "lead"
    assert review_create_args.func.__name__ == "cmd_worker_review_create"
    assert review_create_args.verdict == "approve"
    assert review_create_args.finding == ["scoped"]
    assert review_create_args.required_change == ["none"]
    assert review_create_args.test_reviewed == ["pytest tests/test_workers.py"]
    assert review_create_args.architecture_alignment == "aligned"
    assert dispatch_run_args.func.__name__ == "cmd_worker_dispatch_run"
    assert dispatch_run_args.task_id == ["task-1", "task-2"]
    assert dispatch_run_args.max_workers == 2
    assert dispatch_run_args.plan == '{"summary": "parallel pass"}'
    assert dispatch_run_args.metadata == '{"mode": "parallel_dispatch"}'
    assert dispatch_run_args.actor == "dispatcher"
    assert dispatch_run_args.execute is True
    assert dispatch_run_args.sandbox == "workspace-write"
    assert dispatch_run_args.model == "codex-mini-latest"
    assert dispatch_run_args.no_worktree_isolation is True
    assert dispatch_run_args.worktree_base_ref == "HEAD"
    assert dispatch_run_args.max_tool_rounds == 5
    assert dispatch_run_args.model_timeout_seconds == 16
    assert dispatch_run_args.allow_direct_edits is True
    assert dispatch_show_args.func.__name__ == "cmd_worker_dispatch_show"
    assert dispatch_show_args.sprint_worker_run_id == "sprint-run-1"
    assert dispatch_list_args.func.__name__ == "cmd_worker_dispatch_list"
    assert dispatch_list_args.project_id == "project-1"
    assert dispatch_list_args.sprint_plan_id == "plan-1"
    assert dispatch_list_args.status == "completed"
    assert team_show_args.func.__name__ == "cmd_worker_team_show"
    assert team_show_args.worker_team_id == "team-1"
    assert team_list_args.func.__name__ == "cmd_worker_team_list"
    assert team_list_args.project_id == "project-1"
    assert team_list_args.task_id == "task-1"
    assert team_list_args.status == "running"
    assert team_tasks_args.func.__name__ == "cmd_worker_team_tasks"
    assert team_tasks_args.worker_team_id == "team-1"
    assert team_tasks_args.status == "pending"
    assert team_task_show_args.func.__name__ == "cmd_worker_team_task_show"
    assert team_task_show_args.worker_team_task_id == "team-task-1"
    assert team_review_show_args.func.__name__ == "cmd_worker_team_review_show"
    assert team_review_show_args.worker_team_id == "team-1"
    assert team_review_list_args.func.__name__ == "cmd_worker_team_review_list"
    assert team_review_list_args.project_id == "project-1"
    assert team_review_list_args.task_id == "task-1"
    assert team_review_list_args.status == "failed"
    assert team_review_list_args.decision == "retry_all"
    assert team_review_list_args.pending_only is True
    assert team_review_apply_args.func.__name__ == "cmd_worker_team_review_apply"
    assert team_review_apply_args.worker_team_id == "team-1"
    assert team_review_apply_args.decision == "retry_some"
    assert team_review_apply_args.actor == "operator"
    assert team_task_complete_args.func.__name__ == "cmd_worker_team_task_complete"
    assert team_task_complete_args.worker_team_task_id == "team-task-1"
    assert team_task_complete_args.status == "blocked"
    assert team_task_complete_args.worker_subloop_id == "subloop-1"
    assert team_task_complete_args.result_ref == "artifact-1"
    assert team_task_complete_args.blocker == "needs scope"
    assert team_task_complete_args.actor == "lead"
    assert path_expansion_show_args.func.__name__ == "cmd_worker_path_expansion_show"
    assert path_expansion_show_args.path_expansion_request_id == "expansion-1"
    assert path_expansion_list_args.func.__name__ == "cmd_worker_path_expansion_list"
    assert path_expansion_list_args.project_id == "project-1"
    assert path_expansion_list_args.task_id == "task-1"
    assert path_expansion_list_args.worker_run_id == "run-1"
    assert path_expansion_list_args.status == "approved"
    assert path_expansion_revoke_args.func.__name__ == "cmd_worker_path_expansion_revoke"
    assert path_expansion_revoke_args.path_expansion_request_id == "expansion-1"
    assert path_expansion_revoke_args.reason == "scope no longer needed"
    assert path_expansion_revoke_args.actor == "operator"
    assert review_create_args.reviewer_role == "engineering_lead"
    assert review_create_args.actor == "lead"
    assert review_list_args.func.__name__ == "cmd_worker_review_list"
    assert review_list_args.worker_run_id == "run-1"
    assert review_list_args.task_id == "task-1"


def test_worker_execute_rejects_permissive_model_sandbox_without_worktree_isolation():
    parser = build_parser()
    args = parser.parse_args(
        [
            "debug",
            "worker",
            "run",
            "execute",
            "--task-id",
            "task-1",
            "--execute",
            "--sandbox",
            "danger-full-access",
        ]
    )

    try:
        asyncio.run(args.func(args))
    except SystemExit as exc:
        assert "worktree isolation" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_worker_execute_rejects_permissive_model_sandbox_without_execute_flag():
    parser = build_parser()
    args = parser.parse_args(
        [
            "debug",
            "worker",
            "run",
            "execute",
            "--task-id",
            "task-1",
            "--sandbox",
            "danger-full-access",
        ]
    )

    try:
        asyncio.run(args.func(args))
    except SystemExit as exc:
        assert "worktree isolation" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_worker_dispatch_rejects_permissive_model_sandbox_without_worktree_isolation():
    parser = build_parser()
    args = parser.parse_args(
        [
            "debug",
            "worker",
            "dispatch",
            "run",
            "--project-id",
            "project-1",
            "--execute",
            "--sandbox",
            "danger-full-access",
            "--no-worktree-isolation",
        ]
    )

    try:
        asyncio.run(args.func(args))
    except SystemExit as exc:
        assert "worktree isolation" in str(exc)
    else:
        raise AssertionError("expected SystemExit")


def test_worker_dispatch_rejects_permissive_model_sandbox_without_execute_flag():
    parser = build_parser()
    args = parser.parse_args(
        [
            "debug",
            "worker",
            "dispatch",
            "run",
            "--project-id",
            "project-1",
            "--sandbox",
            "danger-full-access",
            "--no-worktree-isolation",
        ]
    )

    try:
        asyncio.run(args.func(args))
    except SystemExit as exc:
        assert "worktree isolation" in str(exc)
    else:
        raise AssertionError("expected SystemExit")
