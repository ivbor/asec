from __future__ import annotations

from asec.storage.types import DatabaseConnection

import hashlib
import json
import uuid
from dataclasses import dataclass
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import sqlite3

from ..runtime.config import Config, ensure_runtime_dirs
from ..runtime.constants import ARTIFACT_TYPES
from .storage.repositories.artifacts import insert_artifact


@dataclass(frozen=True)
class ArtifactReadResult:
    available: bool
    content: str | None = None
    reason: str | None = None
    content_ref: str | None = None

    def as_missing_payload(self) -> dict[str, Any]:
        return {
            "available": False,
            "reason": self.reason,
            "content_ref": self.content_ref,
        }


ARTIFACT_DIRS = {
    "prompt": "prompts",
    "model_output": "model-outputs",
    "tool_request": "tool-results",
    "tool_result": "tool-results",
    "diff": "diffs",
    "test_log": "test-logs",
    "review_report": "reviews",
    "failure_report": "failures",
    "stub": "stubs",
    "summary": "summaries",
    "architecture_decision": "summaries",
    "prompt_definition": "prompts",
    "audit_event": "audit-events",
    "approval_record": "approvals",
    "requirements_history": "requirements-history",
    "model_invocation": "model-invocations",
    "runtime_log": "runtime-logs",
    "embedding": "embeddings",
    "context_bundle": "context-bundles",
    "worker_plan": "worker-runs",
    "worker_result": "worker-runs",
    "code_audit_report": "code-audits",
    "post_merge_validation": "post-merge-validations",
    "product_validation_report": "product-validations",
}


def now() -> str:
    return datetime.now(UTC).isoformat()


def write_artifact(
    conn: DatabaseConnection,
    config: Config,
    artifact_type: str,
    content: str | dict[str, Any] | list[Any],
    *,
    created_by: str,
    project_id: str | None = None,
    task_id: str | None = None,
    suffix: str = ".json",
) -> str:
    if artifact_type not in ARTIFACT_TYPES:
        raise ValueError(f"unknown artifact_type: {artifact_type}")
    ensure_runtime_dirs(config)
    artifact_id = str(uuid.uuid4())
    if isinstance(content, str):
        data = content
        if suffix == ".json":
            suffix = ".txt"
    else:
        data = json.dumps(content, indent=2, sort_keys=True)
    digest = hashlib.sha256(data.encode("utf-8")).hexdigest()
    directory = config.artifacts_dir / ARTIFACT_DIRS.get(artifact_type, "summaries")
    directory.mkdir(parents=True, exist_ok=True)
    path = directory / f"{artifact_id}{suffix}"
    path.write_text(data, encoding="utf-8")
    insert_artifact(
        conn,
        artifact_id=artifact_id,
        project_id=project_id,
        task_id=task_id,
        artifact_type=artifact_type,
        content_ref=str(path.relative_to(config.root)),
        content_hash=digest,
        created_by=created_by,
        created_at=now(),
    )
    return artifact_id


def read_artifact(config: Config, content_ref: str) -> str:
    path = Path(content_ref)
    if not path.is_absolute():
        path = config.root / path
    if not path.exists() and not Path(content_ref).is_absolute():
        path = config.state_dir.parent / content_ref
    return path.read_text(encoding="utf-8")


def try_read_artifact(config: Config, content_ref: str) -> ArtifactReadResult:
    path = Path(content_ref)
    if not path.is_absolute():
        path = config.root / path
    if not path.exists() and not Path(content_ref).is_absolute():
        path = config.state_dir.parent / content_ref
    try:
        return ArtifactReadResult(available=True, content=path.read_text(encoding="utf-8"), content_ref=content_ref)
    except FileNotFoundError:
        return ArtifactReadResult(available=False, reason="missing_file", content_ref=content_ref)
    except OSError as exc:
        return ArtifactReadResult(available=False, reason=f"read_error:{type(exc).__name__}", content_ref=content_ref)
