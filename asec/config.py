from __future__ import annotations

from dataclasses import dataclass
from pathlib import Path
from typing import Any
import tomllib


@dataclass(frozen=True)
class Config:
    root: Path
    state_dir: Path
    db_path: Path
    artifacts_dir: Path
    prompts_dir: Path
    settings_path: Path
    settings: dict[str, Any]

    @classmethod
    def from_root(cls, root: str | Path | None = None) -> "Config":
        project_root = Path(root or ".").resolve()
        state_dir = project_root / ".asec"
        settings_path = state_dir / "config.toml"
        return cls(
            root=project_root,
            state_dir=state_dir,
            db_path=state_dir / "state.db",
            artifacts_dir=state_dir / "artifacts",
            prompts_dir=project_root / "prompts",
            settings_path=settings_path,
            settings=_load_settings(settings_path),
        )

    @property
    def git_safe_args(self) -> list[str]:
        return ["-c", f"safe.directory={self.root}"]

    def section(self, name: str) -> dict[str, Any]:
        section = self.settings.get(name, {})
        if not isinstance(section, dict):
            raise ValueError(f"config section [{name}] must be a table")
        return section


def _load_settings(path: Path) -> dict[str, Any]:
    if not path.exists():
        return {}
    with path.open("rb") as handle:
        settings = tomllib.load(handle)
    if not isinstance(settings, dict):
        raise ValueError("runtime config must be a TOML table")
    return settings


def ensure_runtime_dirs(config: Config) -> None:
    config.state_dir.mkdir(parents=True, exist_ok=True)
    if not config.settings_path.exists():
        config.settings_path.write_text('[embeddings]\nprovider = "local"\n', encoding="utf-8")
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
        "approvals",
        "requirements-history",
        "context-bundles",
        "worker-runs",
        "code-audits",
    ]:
        (config.artifacts_dir / name).mkdir(parents=True, exist_ok=True)
