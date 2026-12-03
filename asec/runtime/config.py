from __future__ import annotations

import importlib.util
import os
import socket
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path
from typing import Any
import tomllib


POSTGRES_HOST = "postgres"
POSTGRES_PORT = 5432
POSTGRES_DATABASE = "asec"
POSTGRES_USER = "asec"
POSTGRES_PASSWORD = "asec"
POSTGRES_PROBE_TIMEOUT_SECONDS = 0.25
DATABASE_BACKEND_ENV = "ASEC_DATABASE_BACKEND"
DEFAULT_DATABASE_BACKEND = "auto"
POSTGRES_HOST_ENV = "ASEC_POSTGRES_HOST"
POSTGRES_PORT_ENV = "ASEC_POSTGRES_PORT"
POSTGRES_DATABASE_ENV = "ASEC_POSTGRES_DATABASE"
POSTGRES_USER_ENV = "ASEC_POSTGRES_USER"
POSTGRES_PASSWORD_ENV = "ASEC_POSTGRES_PASSWORD"


@dataclass(frozen=True)
class DatabaseSelection:
    preferred_backend: str
    active_backend: str
    sqlite_path: Path
    postgres_url: str
    postgres_available: bool
    fallback_reason: str | None

    def as_dict(self) -> dict[str, Any]:
        return {
            "preferred_backend": self.preferred_backend,
            "active_backend": self.active_backend,
            "sqlite_path": str(self.sqlite_path),
            "postgres_url": self.postgres_url,
            "postgres_available": self.postgres_available,
            "fallback_reason": self.fallback_reason,
        }


@dataclass(frozen=True)
class Config:
    root: Path
    state_dir: Path
    db_path: Path
    artifacts_dir: Path
    prompts_dir: Path
    settings_path: Path
    settings: dict[str, Any]
    database: DatabaseSelection

    @classmethod
    def from_root(cls, root: str | Path | None = None, *, database_backend: str | None = None) -> "Config":
        project_root = Path(root or ".").resolve()
        state_dir = project_root / ".asec"
        settings_path = state_dir / "config.toml"
        db_path = state_dir / "state.db"
        prompts_dir = _resolve_prompts_dir(project_root)
        return cls(
            root=project_root,
            state_dir=state_dir,
            db_path=db_path,
            artifacts_dir=state_dir / "artifacts",
            prompts_dir=prompts_dir,
            settings_path=settings_path,
            settings=_load_settings(settings_path),
            database=select_database(db_path, requested_backend=database_backend),
        )

    def with_root(self, root: str | Path) -> "Config":
        return Config(
            root=Path(root).resolve(),
            state_dir=self.state_dir,
            db_path=self.db_path,
            artifacts_dir=self.artifacts_dir,
            prompts_dir=self.prompts_dir,
            settings_path=self.settings_path,
            settings=self.settings,
            database=self.database,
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


def _resolve_prompts_dir(project_root: Path) -> Path:
    project_prompts_dir = project_root / "prompts"
    if project_prompts_dir.exists():
        return project_prompts_dir
    package_prompts_dir = Path(__file__).resolve().parents[2] / "prompts"
    return package_prompts_dir


def select_database(sqlite_path: Path, *, requested_backend: str | None = None) -> DatabaseSelection:
    requested_backend = (requested_backend or os.environ.get(DATABASE_BACKEND_ENV, DEFAULT_DATABASE_BACKEND)).strip().lower()
    if requested_backend not in {"auto", "sqlite", "postgres", "postgresql"}:
        raise ValueError(f"unsupported {DATABASE_BACKEND_ENV}: {requested_backend}")
    if requested_backend == "sqlite":
        return DatabaseSelection(
            preferred_backend="sqlite",
            active_backend="sqlite",
            sqlite_path=sqlite_path,
            postgres_url=_postgres_url(),
            postgres_available=False,
            fallback_reason=None,
        )
    postgres_available = probe_postgres()
    driver_available = postgres_driver_available()
    if postgres_available and driver_available:
        return DatabaseSelection(
            preferred_backend="postgresql",
            active_backend="postgresql",
            sqlite_path=sqlite_path,
            postgres_url=_postgres_url(),
            postgres_available=True,
            fallback_reason=None,
        )
    if requested_backend in {"postgres", "postgresql"}:
        if not postgres_available:
            raise RuntimeError("PostgreSQL backend requested but postgres is unavailable")
        raise RuntimeError("PostgreSQL backend requested but optional postgres driver is missing")
    if not postgres_available:
        fallback_reason = "postgresql_unavailable"
    else:
        fallback_reason = "postgresql_driver_missing"
    return DatabaseSelection(
        preferred_backend="postgresql",
        active_backend="sqlite",
        sqlite_path=sqlite_path,
        postgres_url=_postgres_url(),
        postgres_available=postgres_available,
        fallback_reason=fallback_reason,
    )


@lru_cache(maxsize=1)
def probe_postgres() -> bool:
    try:
        with socket.create_connection((_postgres_host(), _postgres_port()), timeout=POSTGRES_PROBE_TIMEOUT_SECONDS):
            return True
    except OSError:
        return False


def postgres_driver_available() -> bool:
    return importlib.util.find_spec("psycopg") is not None


def _postgres_url() -> str:
    return (
        f"postgresql://{_postgres_user()}:{_postgres_password()}"
        f"@{_postgres_host()}:{_postgres_port()}/{_postgres_database()}"
    )


def _postgres_host() -> str:
    return os.environ.get(POSTGRES_HOST_ENV, POSTGRES_HOST)


def _postgres_port() -> int:
    return int(os.environ.get(POSTGRES_PORT_ENV, str(POSTGRES_PORT)))


def _postgres_database() -> str:
    return os.environ.get(POSTGRES_DATABASE_ENV, POSTGRES_DATABASE)


def _postgres_user() -> str:
    return os.environ.get(POSTGRES_USER_ENV, POSTGRES_USER)


def _postgres_password() -> str:
    return os.environ.get(POSTGRES_PASSWORD_ENV, POSTGRES_PASSWORD)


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
