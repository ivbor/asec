"""Runtime-owned verification for declared serial-case commands."""

from __future__ import annotations

import sys
from dataclasses import dataclass
from pathlib import Path

from asec.monitoring.artifacts import write_artifact
from asec.runtime.config import Config
from asec.storage.types import DatabaseConnection
from asec.tools.adapters.command_runner import run_command

from .catalogue import Verification


@dataclass(frozen=True)
class VerificationEvidence:
    command: tuple[str, ...]
    exit_code: int
    stdout: str
    stderr: str
    error_class: str | None
    duration_ms: int
    artifact_id: str | None = None

    @property
    def status(self) -> Verification:
        return Verification.PASSED if self.exit_code == 0 else Verification.FAILED


async def run_declared_verification(
    root: Path,
    command: list[str],
    *,
    timeout_seconds: int | None = None,
) -> VerificationEvidence:
    """Execute one operator-declared argv command and retain all result facts.

    The function deliberately accepts no model-provided command. Callers must
    pass the case's predeclared verification command.
    """
    if not command or not all(isinstance(part, str) and part.strip() for part in command):
        raise ValueError("declared verification command must be a non-empty argv list")
    resolved = [sys.executable, *command[1:]] if Path(command[0]).name == "python" else list(command)
    result = await run_command(resolved, root.resolve(), timeout_seconds)
    return VerificationEvidence(
        command=tuple(command),
        exit_code=result.exit_code,
        stdout=result.stdout,
        stderr=result.stderr,
        error_class=result.error_class,
        duration_ms=result.duration_ms,
    )


def record_verification_evidence(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    project_id: str,
    evidence: VerificationEvidence,
    worker_run_id: str | None = None,
) -> VerificationEvidence:
    """Persist runtime verifier facts as an existing ``test_log`` artifact."""
    artifact_id = write_artifact(
        conn,
        config,
        "test_log",
        {
            "decision_graph": True,
            "worker_run_id": worker_run_id,
            "command": list(evidence.command),
            "exit_code": evidence.exit_code,
            "stdout": evidence.stdout,
            "stderr": evidence.stderr,
            "error_class": evidence.error_class,
            "duration_ms": evidence.duration_ms,
            "status": evidence.status.value,
        },
        created_by="decision_graph_verifier",
        project_id=project_id,
        task_id=task_id,
    )
    return VerificationEvidence(
        command=evidence.command,
        exit_code=evidence.exit_code,
        stdout=evidence.stdout,
        stderr=evidence.stderr,
        error_class=evidence.error_class,
        duration_ms=evidence.duration_ms,
        artifact_id=artifact_id,
    )


