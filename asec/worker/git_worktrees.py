from __future__ import annotations

import hashlib
import asyncio
import shutil
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..runtime.config import Config


@dataclass(frozen=True)
class GitWorktree:
    path: Path
    base_ref: str

    async def remove(self, config: Config) -> None:
        completed = await _run_git(
            "git",
            *config.git_safe_args,
            "-C",
            str(config.root),
            "worktree",
            "remove",
            "--force",
            str(self.path),
        )
        if completed.returncode != 0 and self.path.exists():
            shutil.rmtree(self.path)


async def create_git_worktree(
    config: Config,
    *,
    name: str,
    base_ref: str = "HEAD",
    parent: Path | None = None,
) -> GitWorktree:
    await _require_git_repo(config)
    worktree_parent = parent or _default_worktree_parent(config)
    worktree_parent.mkdir(parents=True, exist_ok=True)
    worktree_path = worktree_parent / _safe_worktree_name(name)
    if worktree_path.exists():
        shutil.rmtree(worktree_path)
    completed = await _run_git(
        "git",
        *config.git_safe_args,
        "-C",
        str(config.root),
        "worktree",
        "add",
        "--detach",
        str(worktree_path),
        base_ref,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"git worktree add failed: {completed.stderr.strip() or completed.stdout.strip()}")
    return GitWorktree(path=worktree_path, base_ref=base_ref)


async def _require_git_repo(config: Config) -> None:
    completed = await _run_git("git", *config.git_safe_args, "-C", str(config.root), "rev-parse", "--is-inside-work-tree")
    if completed.returncode != 0 or completed.stdout.strip() != "true":
        raise RuntimeError("git worktree isolation requires the project root to be inside a git repository")


def _default_worktree_parent(config: Config) -> Path:
    digest = hashlib.sha256(str(config.root).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / "asec-worktrees" / digest


def _safe_worktree_name(name: str) -> str:
    return "".join(character if character.isalnum() or character in {"-", "_"} else "-" for character in name)


async def _run_git(*command: str) -> _CompletedGitProcess:
    process = await asyncio.create_subprocess_exec(
        *command,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    stdout, stderr = await process.communicate()
    return _CompletedGitProcess(
        returncode=process.returncode or 0,
        stdout=stdout.decode("utf-8", errors="replace"),
        stderr=stderr.decode("utf-8", errors="replace"),
    )


@dataclass(frozen=True)
class _CompletedGitProcess:
    returncode: int
    stdout: str
    stderr: str
