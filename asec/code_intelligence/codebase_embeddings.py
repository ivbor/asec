from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import uuid
from pathlib import Path
from typing import Any

from asec.code_intelligence.codebase_views import code_embedding_dict
from asec.code_intelligence.embeddings import EmbeddingInput, EmbeddingProvider, embedding_provider_from_config
from asec.code_intelligence.storage.repositories import code_intelligence as code_intelligence_repo
from asec.monitoring.artifacts import now, write_artifact
from asec.monitoring.audit import record_event
from asec.runtime.config import Config


def generate_code_file_embeddings(
    conn: DatabaseConnection,
    config: Config,
    codebase_map_id: str,
    *,
    actor: str = "operator",
    provider: EmbeddingProvider | None = None,
) -> dict[str, Any]:
    codebase_map = _require_codebase_map(conn, codebase_map_id)
    repo_root = Path(codebase_map["repo_path"]).resolve()
    timestamp = now()
    embedding_provider = provider or embedding_provider_from_config(config)
    files = code_intelligence_repo.list_embeddable_code_files(conn, codebase_map_id=codebase_map_id)
    generated_paths: list[str] = []
    for file_row in files:
        path = repo_root / file_row["path"]
        if not path.exists() or not path.is_file():
            continue
        content = path.read_text(encoding="utf-8")
        embedding = embedding_provider.embed(
            EmbeddingInput(
                scope_type="code_file",
                scope_path=file_row["path"],
                content=content,
                source_hash=file_row["content_hash"],
                metadata={"language": file_row["language"] or "unknown"},
            )
        )
        embedding_ref = write_artifact(
            conn,
            config,
            "embedding",
            {
                "provider": embedding.provider,
                "dimensions": embedding.dimensions,
                "scope_type": "code_file",
                "scope_path": file_row["path"],
                "source_hash": file_row["content_hash"],
                "metadata": embedding.metadata,
                "vector": embedding.vector,
            },
            created_by=actor,
            project_id=codebase_map["project_id"],
        )
        code_intelligence_repo.replace_code_file_summary(
            conn,
            summary_id=str(uuid.uuid4()),
            project_id=codebase_map["project_id"],
            scope_path=file_row["path"],
            source_hash=file_row["content_hash"],
            summary=f"File embedding for {file_row['path']}",
            embedding_ref=embedding_ref,
            generated_at=timestamp,
        )
        generated_paths.append(file_row["path"])
    record_event(
        conn,
        config,
        actor=actor,
        event_type="code_embeddings.generated",
        target_type="codebase_map",
        target_id=codebase_map_id,
        metadata={
            "project_id": codebase_map["project_id"],
            "provider": embedding_provider.name,
            "count": len(generated_paths),
        },
    )
    return {
        "codebase_map_id": codebase_map_id,
        "provider": embedding_provider.name,
        "count": len(generated_paths),
        "paths": generated_paths,
    }


def list_code_embeddings(conn: DatabaseConnection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    codebase_map = _require_codebase_map(conn, codebase_map_id)
    rows = code_intelligence_repo.list_code_file_embeddings(conn, project_id=codebase_map["project_id"])
    return [code_embedding_dict(row) for row in rows]


def _require_codebase_map(conn: DatabaseConnection, codebase_map_id: str) -> sqlite3.Row:
    row = code_intelligence_repo.get_codebase_map(conn, codebase_map_id)
    if row is None:
        raise ValueError(f"codebase map not found: {codebase_map_id}")
    return row
