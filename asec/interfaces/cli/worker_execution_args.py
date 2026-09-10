from __future__ import annotations

import argparse
from typing import Literal


WorktreeIsolationFlag = Literal["enable", "disable"]


def add_max_edits_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument(
        "--max-edits",
        "--max-tool-rounds",
        dest="max_tool_rounds",
        type=int,
        default=3,
        help=(
            "Maximum supervised write_file/edit_file attempts per worker; read-only discovery and validation "
            "rounds do not consume this budget. --max-tool-rounds is retained as a compatibility alias."
        ),
    )


def add_worker_model_execution_arguments(
    parser: argparse.ArgumentParser,
    *,
    worktree_isolation_flag: WorktreeIsolationFlag,
) -> None:
    parser.add_argument(
        "--execute",
        action="store_true",
        help="Deprecated compatibility flag; worker commands always call Codex CLI",
    )
    parser.add_argument(
        "--sandbox",
        default="workspace-write",
        choices=["read-only", "workspace-write", "danger-full-access"],
        help="Codex CLI sandbox mode",
    )
    if worktree_isolation_flag == "enable":
        parser.add_argument(
            "--worktree-isolation",
            action="store_true",
            help="Run the worker in a temporary git worktree and copy back owned-path changes",
        )
    else:
        parser.add_argument(
            "--no-worktree-isolation",
            action="store_true",
            help="Run dispatched workers in the main workspace instead of temporary git worktrees",
        )
    parser.add_argument("--worktree-base-ref", default="HEAD")
    add_max_edits_argument(parser)
    parser.add_argument(
        "--model-timeout-seconds",
        type=float,
        default=300,
        help="Timeout for each Codex CLI model invocation, separate from tool execution timeouts",
    )
    parser.add_argument(
        "--model",
        help="Codex model ID to use for this worker Codex CLI invocation",
    )
    parser.add_argument(
        "--allow-direct-edits",
        action="store_true",
        help="Allow model filesystem edits instead of requiring supervised tool requests",
    )


def validate_model_sandbox_with_isolation(
    *,
    execute_model: bool,
    enforce_tool_loop: bool,
    model_sandbox: str,
    isolate_worktrees: bool,
    command_name: str,
) -> None:
    if execute_model and enforce_tool_loop and not isolate_worktrees and model_sandbox != "read-only":
        raise SystemExit(
            f"{command_name} requires worktree isolation when the Codex model sandbox is not read-only; "
            "enable worktree isolation or use read-only model sandbox"
        )
