from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path


@dataclass(frozen=True)
class Config:
    root: Path
    state_dir: Path
    db_path: Path
    artifacts_dir: Path
    prompts_dir: Path

    @classmethod
    def from_root(cls, root: str | Path | None = None) -> "Config":
        project_root = Path(root or ".").resolve()
        state_dir = project_root / ".asec"
        return cls(
            root=project_root,
            state_dir=state_dir,
            db_path=state_dir / "state.db",
            artifacts_dir=state_dir / "artifacts",
            prompts_dir=project_root / "prompts",
        )

    @property
    def git_safe_args(self) -> list[str]:
        return ["-c", f"safe.directory={self.root}"]


def ensure_runtime_dirs(config: Config) -> None:
    config.state_dir.mkdir(parents=True, exist_ok=True)
    for name in [
        "prompts",
        "model-outputs",
        "tool-results",
        "diffs",
        "test-logs",
        "reviews",
        "failures",
        "stubs",
        "summaries",
        "audit-events",
    ]:
        (config.artifacts_dir / name).mkdir(parents=True, exist_ok=True)

