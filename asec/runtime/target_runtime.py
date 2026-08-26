"""Selection rules for executing commands in a target repository runtime.

The ASEC interpreter runs orchestration code. Target code and tests must use a
target-owned interpreter or the explicitly provisioned target container. This
module only discovers and describes that runtime; it does not install packages
or execute commands.
"""

from __future__ import annotations

import os
from dataclasses import dataclass
from pathlib import Path


TARGET_PYTHON_ENV = "ASEC_TARGET_PYTHON"
TARGET_RUNTIME_ENV = "ASEC_TARGET_RUNTIME"
TARGET_RUNTIME_NETWORK_HOST_ENV = "ASEC_TARGET_RUNTIME_NETWORK_HOST"
TARGET_RUNTIME_POSTGRES_PORT_ENV = "ASEC_TARGET_RUNTIME_POSTGRES_PORT"


@dataclass(frozen=True)
class TargetRuntime:
    kind: str
    executable: Path | None
    working_directory: Path
    source: str

    @property
    def available(self) -> bool:
        return self.kind != "unavailable"

    @property
    def environment(self) -> dict[str, str]:
        package_root = self.working_directory / "excel_parcer"
        environment: dict[str, str] = {}
        if (package_root / "excel_parcer").is_dir():
            environment["PYTHONPATH"] = str(package_root)
        network_host = os.environ.get(TARGET_RUNTIME_NETWORK_HOST_ENV, "").strip()
        if network_host:
            # Target projects commonly read these service endpoints from their
            # environment files. The explicit runtime host must win over a
            # localhost value when tests run inside the ASEC container.
            for variable in ("POSTGRES_HOST", "DATABASE_HOST", "DB_HOST", "REDIS_HOST"):
                environment[variable] = network_host
        postgres_port = os.environ.get(TARGET_RUNTIME_POSTGRES_PORT_ENV, "").strip()
        if postgres_port:
            environment["POSTGRES_PORT"] = postgres_port
        return environment


def select_target_runtime(repo: str | Path) -> TargetRuntime:
    root = Path(repo).resolve()
    configured = os.environ.get(TARGET_PYTHON_ENV)
    if configured:
        executable = _resolve_executable(root, configured)
        if executable is not None:
            return TargetRuntime("python", executable, root, "configured")
        return TargetRuntime("unavailable", None, root, "configured interpreter does not exist")

    for runtime_root in _runtime_roots(root):
        for relative in (".asec/runtime/.venv/bin/python", ".venv/bin/python", "venv/bin/python"):
            executable = runtime_root / relative
            if executable.is_file() and os.access(executable, os.X_OK):
                source = relative if runtime_root == root else f"{runtime_root.name}/{relative}"
                return TargetRuntime("python", executable, root, source)

    if os.environ.get(TARGET_RUNTIME_ENV) == "1":
        return TargetRuntime("container", None, root, "target container")
    return TargetRuntime("unavailable", None, root, "no target interpreter or container runtime")


def _resolve_executable(root: Path, value: str) -> Path | None:
    candidate = Path(value)
    if not candidate.is_absolute():
        candidate = root / candidate
    candidate = candidate.resolve()
    return candidate if candidate.is_file() and os.access(candidate, os.X_OK) else None


def _runtime_roots(root: Path) -> list[Path]:
    """Include nested package directories whose runtime belongs to the repo."""
    return [root, *root.parents]
