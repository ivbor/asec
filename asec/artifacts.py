from __future__ import annotations

import hashlib
import json
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

import sqlite3

from .config import Config, ensure_runtime_dirs
from .constants import ARTIFACT_TYPES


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
    "embedding": "embeddings",
    "context_bundle": "context-bundles",
    "worker_plan": "worker-runs",
    "worker_result": "worker-runs",
    "code_audit_report": "code-audits",
    "post_merge_validation": "post-merge-validations",
}


def now() -> str:
    return datetime.now(UTC).isoformat()


def write_artifact(
    conn: sqlite3.Connection,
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
    conn.execute(
        """
        INSERT INTO artifacts
            (id, project_id, task_id, artifact_type, content_ref, content_hash, created_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (artifact_id, project_id, task_id, artifact_type, str(path.relative_to(config.root)), digest, created_by, now()),
    )
    return artifact_id


def read_artifact(config: Config, content_ref: str) -> str:
    path = Path(content_ref)
    if not path.is_absolute():
        path = config.root / path
    return path.read_text(encoding="utf-8")
