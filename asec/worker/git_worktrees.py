from __future__ import annotations

import hashlib
import shutil
import subprocess
import tempfile
from dataclasses import dataclass
from pathlib import Path

from ..runtime.config import Config


@dataclass(frozen=True)
class GitWorktree:
    path: Path
    base_ref: str

    def remove(self, config: Config) -> None:
        completed = subprocess.run(
            ["git", *config.git_safe_args, "-C", str(config.root), "worktree", "remove", "--force", str(self.path)],
            capture_output=True,
            text=True,
            check=False,
        )
        if completed.returncode != 0 and self.path.exists():
            shutil.rmtree(self.path)


def create_git_worktree(
    config: Config,
    *,
    name: str,
    base_ref: str = "HEAD",
    parent: Path | None = None,
) -> GitWorktree:
    _require_git_repo(config)
    worktree_parent = parent or _default_worktree_parent(config)
    worktree_parent.mkdir(parents=True, exist_ok=True)
    worktree_path = worktree_parent / _safe_worktree_name(name)
    if worktree_path.exists():
        shutil.rmtree(worktree_path)
    completed = subprocess.run(
        [
            "git",
            *config.git_safe_args,
            "-C",
            str(config.root),
            "worktree",
            "add",
            "--detach",
            str(worktree_path),
            base_ref,
        ],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0:
        raise RuntimeError(f"git worktree add failed: {completed.stderr.strip() or completed.stdout.strip()}")
    return GitWorktree(path=worktree_path, base_ref=base_ref)


def _require_git_repo(config: Config) -> None:
    completed = subprocess.run(
        ["git", *config.git_safe_args, "-C", str(config.root), "rev-parse", "--is-inside-work-tree"],
        capture_output=True,
        text=True,
        check=False,
    )
    if completed.returncode != 0 or completed.stdout.strip() != "true":
        raise RuntimeError("git worktree isolation requires the project root to be inside a git repository")


def _default_worktree_parent(config: Config) -> Path:
    digest = hashlib.sha256(str(config.root).encode("utf-8")).hexdigest()[:12]
    return Path(tempfile.gettempdir()) / "asec-worktrees" / digest


def _safe_worktree_name(name: str) -> str:
    return "".join(character if character.isalnum() or character in {"-", "_"} else "-" for character in name)
