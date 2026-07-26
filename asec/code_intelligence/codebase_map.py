from __future__ import annotations

import hashlib
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from asec.artifacts import now, write_artifact
from asec.audit import record_event
from asec.config import Config
from asec.code_intelligence.ctags import SymbolProvider
from asec.code_intelligence.detector import AdapterRegistry
from asec.code_intelligence.embeddings import EmbeddingInput, EmbeddingProvider, embedding_provider_from_config
from asec.code_intelligence.symbol_providers import symbol_provider_from_config
from asec.model_clients.base import ModelClient, ModelRequest
from asec.model_errors import classify_model_response
from asec.model_invocations import create_model_invocation_result
from asec.models import ModelInvocationResultCreate


IGNORED_DIRS = {
    ".asec",
    ".git",
    ".mypy_cache",
    ".pytest_cache",
    ".ruff_cache",
    ".tox",
    ".venv",
    "__pycache__",
    "build",
    "dist",
    "node_modules",
    "prompts",
}

GENERATED_DIRS = {"build", "dist"}
MAPPING_RULE_TYPES = {"ignore", "generated", "source_root", "test_root"}


def create_empty_codebase_map(
    conn: sqlite3.Connection,
    config: Config,
    *,
    project_id: str,
    repo_path: str,
    actor: str = "operator",
) -> str:
    _require_project(conn, project_id)
    existing = conn.execute("SELECT id FROM codebase_maps WHERE project_id = ?", (project_id,)).fetchone()
    if existing is not None:
        return existing["id"]
    map_id = str(uuid.uuid4())
    timestamp = now()
    resolved_repo_path = str(Path(repo_path).resolve())
    conn.execute(
        """
        INSERT INTO codebase_maps
            (id, project_id, repo_path, status, languages, frameworks, source_roots,
             test_roots, ignored_paths, generated_paths, unsupported_paths, entry_points,
             ownership_hints, last_scan_at, created_at, updated_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            map_id,
            project_id,
            resolved_repo_path,
            "empty",
            "[]",
            "[]",
            "[]",
            "[]",
            "[]",
            "[]",
            "[]",
            "[]",
            "[]",
            None,
            timestamp,
            timestamp,
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="codebase_map.created",
        target_type="codebase_map",
        target_id=map_id,
        metadata={"project_id": project_id, "repo_path": resolved_repo_path, "status": "empty"},
    )
    return map_id


def get_codebase_map(conn: sqlite3.Connection, map_id: str) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM codebase_maps WHERE id = ?", (map_id,)).fetchone()
    if row is None:
        raise ValueError(f"codebase map not found: {map_id}")
    return _codebase_map_dict(row)


def list_codebase_maps(conn: sqlite3.Connection, *, project_id: str | None = None) -> list[dict[str, Any]]:
    if project_id is None:
        rows = conn.execute("SELECT * FROM codebase_maps ORDER BY created_at DESC").fetchall()
    else:
        rows = conn.execute(
            "SELECT * FROM codebase_maps WHERE project_id = ? ORDER BY created_at DESC",
            (project_id,),
        ).fetchall()
    return [_codebase_map_dict(row) for row in rows]


def scan_codebase_map(
    conn: sqlite3.Connection,
    config: Config,
    map_id: str,
    *,
    actor: str = "operator",
    registry: AdapterRegistry | None = None,
    symbol_provider: SymbolProvider | None = None,
) -> dict[str, Any]:
    row = conn.execute("SELECT * FROM codebase_maps WHERE id = ?", (map_id,)).fetchone()
    if row is None:
        raise ValueError(f"codebase map not found: {map_id}")
    repo_root = Path(row["repo_path"]).resolve()
    if not repo_root.exists() or not repo_root.is_dir():
        raise ValueError(f"codebase map repo path is not a directory: {repo_root}")
    detector = registry or AdapterRegistry()
    configured_symbol_provider = symbol_provider or symbol_provider_from_config(config)
    provider_available = configured_symbol_provider is not None and configured_symbol_provider.is_available()
    timestamp = now()
    rules = list_code_mapping_rules(conn, codebase_map_id=map_id)
    ignored_paths = sorted(IGNORED_DIRS | _rule_paths(rules, "ignore"))
    generated_paths = sorted(GENERATED_DIRS | _rule_paths(rules, "generated"))
    source_roots = sorted(_rule_paths(rules, "source_root"))
    test_roots = sorted(_rule_paths(rules, "test_root"))
    files = _inventory_files(repo_root, ignored_paths)
    python_module_index = _python_module_index(files, repo_root)
    unsupported_paths: list[str] = []
    languages: set[str] = set()
    existing_file_ids = [
        file_row["id"]
        for file_row in conn.execute("SELECT id FROM code_files WHERE codebase_map_id = ?", (map_id,)).fetchall()
    ]
    if existing_file_ids:
        conn.executemany(
            "DELETE FROM symbol_descriptions WHERE code_symbol_id IN (SELECT id FROM code_symbols WHERE code_file_id = ?)",
            [(file_id,) for file_id in existing_file_ids],
        )
        conn.executemany("DELETE FROM code_symbols WHERE code_file_id = ?", [(file_id,) for file_id in existing_file_ids])
    conn.execute("DELETE FROM code_dependency_edges WHERE codebase_map_id = ?", (map_id,))
    conn.execute("DELETE FROM code_files WHERE codebase_map_id = ?", (map_id,))
    for path in files:
        relative_path = str(path.relative_to(repo_root))
        detection = detector.detect_file(path, repo_root)
        if detection.supported:
            languages.add(detection.language)
        else:
            unsupported_paths.append(relative_path)
        code_file_id = str(uuid.uuid4())
        content_hash = _file_hash(path)
        conn.execute(
            """
            INSERT INTO code_files
                (id, codebase_map_id, path, language, adapter, content_hash, is_supported,
                 is_test, is_generated, scan_status, last_scanned_at, created_at, updated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                code_file_id,
                map_id,
                relative_path,
                detection.language,
                detection.adapter_name,
                content_hash,
                1 if detection.supported else 0,
                1 if _is_test_path(relative_path, test_roots) else 0,
                1 if _is_generated_path(relative_path, generated_paths) else 0,
                "ready" if detection.supported else "unsupported",
                timestamp,
                timestamp,
                timestamp,
            ),
        )
        if detection.supported:
            adapter = detector.adapter_for_file(path, repo_root)
            if adapter is not None:
                content = path.read_text(encoding="utf-8")
                symbols = (
                    configured_symbol_provider.extract_symbols(path, repo_root=repo_root)
                    if provider_available
                    else adapter.extract_symbols(path, content)
                )
                _persist_symbols(
                    conn,
                    code_file_id,
                    relative_path,
                    detection.language,
                    symbols,
                    content_hash,
                    timestamp,
                )
                _persist_dependency_edges(
                    conn,
                    map_id,
                    adapter.extract_dependencies(path, content, source_path=relative_path),
                    python_module_index,
                    timestamp,
                )
    project_detections = detector.detect_project(repo_root)
    languages.update(detection.language for detection in project_detections if detection.supported)
    conn.execute(
        """
        UPDATE codebase_maps
        SET status = ?, languages = ?, source_roots = ?, test_roots = ?,
            ignored_paths = ?, generated_paths = ?,
            unsupported_paths = ?, last_scan_at = ?, updated_at = ?
        WHERE id = ?
        """,
        (
            "ready",
            json.dumps(sorted(languages)),
            json.dumps(source_roots),
            json.dumps(test_roots),
            json.dumps(ignored_paths),
            json.dumps(generated_paths),
            json.dumps(sorted(unsupported_paths)),
            timestamp,
            timestamp,
            map_id,
        ),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="codebase_map.scanned",
        target_type="codebase_map",
        target_id=map_id,
        metadata={
            "project_id": row["project_id"],
            "repo_path": str(repo_root),
            "file_count": len(files),
            "languages": sorted(languages),
            "unsupported_count": len(unsupported_paths),
        },
    )
    return {
        "codebase_map_id": map_id,
        "file_count": len(files),
        "languages": sorted(languages),
        "unsupported_paths": sorted(unsupported_paths),
    }


def list_code_files(conn: sqlite3.Connection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        "SELECT * FROM code_files WHERE codebase_map_id = ? ORDER BY path",
        (codebase_map_id,),
    ).fetchall()
    return [_code_file_dict(row) for row in rows]


def list_code_symbols(conn: sqlite3.Connection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT symbols.*
        FROM code_symbols symbols
        JOIN code_files files ON files.id = symbols.code_file_id
        WHERE files.codebase_map_id = ?
        ORDER BY symbols.path, symbols.line_start, symbols.qualified_name
        """,
        (codebase_map_id,),
    ).fetchall()
    return [_code_symbol_dict(row) for row in rows]


def list_symbol_descriptions(conn: sqlite3.Connection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT descriptions.*, symbols.path, symbols.qualified_name
        FROM symbol_descriptions descriptions
        JOIN code_symbols symbols ON symbols.id = descriptions.code_symbol_id
        JOIN code_files files ON files.id = symbols.code_file_id
        WHERE files.codebase_map_id = ?
        ORDER BY symbols.path, symbols.line_start, symbols.qualified_name, descriptions.source_type
        """,
        (codebase_map_id,),
    ).fetchall()
    return [_symbol_description_dict(row) for row in rows]


def generate_model_symbol_descriptions(
    conn: sqlite3.Connection,
    config: Config,
    codebase_map_id: str,
    *,
    candidate_symbol_ids: list[str],
    model_client: ModelClient,
    actor: str = "code_intelligence",
) -> dict[str, Any]:
    codebase_map = _require_codebase_map(conn, codebase_map_id)
    timestamp = now()
    prompt_definition_id = _ensure_symbol_description_prompt_definition(conn)
    generated: list[str] = []
    skipped_cached: list[str] = []
    failed: list[dict[str, str]] = []
    for symbol in _candidate_symbols(conn, codebase_map_id, candidate_symbol_ids):
        source_hash = symbol["content_hash"]
        cached = conn.execute(
            """
            SELECT id
            FROM symbol_descriptions
            WHERE code_symbol_id = ? AND source_hash = ? AND source_type = ?
            """,
            (symbol["id"], source_hash, "model"),
        ).fetchone()
        if cached is not None:
            skipped_cached.append(symbol["id"])
            continue
        prompt = _symbol_description_prompt(symbol)
        response = model_client.complete(
            ModelRequest(
                prompt=prompt,
                working_directory=str(Path(codebase_map["repo_path"]).resolve()),
                metadata={
                    "codebase_map_id": codebase_map_id,
                    "symbol_id": symbol["id"],
                    "symbol": symbol["qualified_name"],
                },
            )
        )
        classification = classify_model_response(response)
        invocation_id = create_model_invocation_result(
            conn,
            config,
            ModelInvocationResultCreate(
                role="code_intelligence_symbol_description",
                prompt_definition_id=prompt_definition_id,
                model=response.model,
                exit_code=response.exit_code,
                error_class=classification.error_class,
                retryable=classification.retryable,
                resolution_strategy=classification.resolution_strategy,
                prompt=prompt,
                output=response.content,
                stderr=response.stderr,
                token_usage=response.token_usage,
                project_id=codebase_map["project_id"],
                metadata={
                    "codebase_map_id": codebase_map_id,
                    "symbol_id": symbol["id"],
                    "symbol": symbol["qualified_name"],
                    "path": symbol["path"],
                    "reason": classification.reason,
                },
            ),
            actor=actor,
        )
        if classification.error_class != "none":
            failed.append(
                {
                    "symbol_id": symbol["id"],
                    "qualified_name": symbol["qualified_name"],
                    "error_class": classification.error_class,
                    "resolution_strategy": classification.resolution_strategy,
                    "invocation_id": invocation_id,
                }
            )
            continue
        conn.execute(
            """
            INSERT INTO symbol_descriptions
                (id, code_symbol_id, source_hash, description, source_type,
                 source_quality, metadata, generated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                symbol["id"],
                source_hash,
                response.content.strip(),
                "model",
                "generated",
                json.dumps(
                    {
                        "invocation_id": invocation_id,
                        "model": response.model or "",
                        "prompt_definition_id": prompt_definition_id,
                    },
                    sort_keys=True,
                ),
                timestamp,
            ),
        )
        generated.append(symbol["id"])
    record_event(
        conn,
        config,
        actor=actor,
        event_type="symbol_descriptions.generated",
        target_type="codebase_map",
        target_id=codebase_map_id,
        metadata={
            "project_id": codebase_map["project_id"],
            "candidate_count": len(candidate_symbol_ids),
            "generated_count": len(generated),
            "skipped_cached_count": len(skipped_cached),
            "failed_count": len(failed),
        },
    )
    return {
        "codebase_map_id": codebase_map_id,
        "generated_symbol_ids": generated,
        "skipped_cached_symbol_ids": skipped_cached,
        "failed": failed,
    }


def list_code_dependency_edges(conn: sqlite3.Connection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT *
        FROM code_dependency_edges
        WHERE codebase_map_id = ?
        ORDER BY source_path, target
        """,
        (codebase_map_id,),
    ).fetchall()
    return [_code_dependency_edge_dict(row) for row in rows]


def add_code_mapping_rule(
    conn: sqlite3.Connection,
    config: Config,
    *,
    codebase_map_id: str,
    rule_type: str,
    path_pattern: str,
    actor: str = "operator",
) -> str:
    _require_codebase_map(conn, codebase_map_id)
    if rule_type not in MAPPING_RULE_TYPES:
        raise ValueError(f"unsupported code mapping rule type: {rule_type}")
    normalized_path = _normalize_rule_path(path_pattern)
    rule_id = str(uuid.uuid4())
    timestamp = now()
    conn.execute(
        """
        INSERT INTO code_mapping_rules
            (id, codebase_map_id, rule_type, path_pattern, created_by, created_at)
        VALUES (?, ?, ?, ?, ?, ?)
        ON CONFLICT(codebase_map_id, rule_type, path_pattern) DO UPDATE SET
            created_by = excluded.created_by,
            created_at = excluded.created_at
        """,
        (rule_id, codebase_map_id, rule_type, normalized_path, actor, timestamp),
    )
    row = conn.execute(
        "SELECT id FROM code_mapping_rules WHERE codebase_map_id = ? AND rule_type = ? AND path_pattern = ?",
        (codebase_map_id, rule_type, normalized_path),
    ).fetchone()
    conn.execute(
        "UPDATE codebase_maps SET status = ?, updated_at = ? WHERE id = ?",
        ("stale", timestamp, codebase_map_id),
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="code_mapping_rule.upserted",
        target_type="codebase_map",
        target_id=codebase_map_id,
        metadata={"rule_type": rule_type, "path_pattern": normalized_path},
    )
    return row["id"]


def list_code_mapping_rules(conn: sqlite3.Connection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT *
        FROM code_mapping_rules
        WHERE codebase_map_id = ?
        ORDER BY rule_type, path_pattern
        """,
        (codebase_map_id,),
    ).fetchall()
    return [_code_mapping_rule_dict(row) for row in rows]


def generate_code_file_embeddings(
    conn: sqlite3.Connection,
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
    files = conn.execute(
        """
        SELECT *
        FROM code_files
        WHERE codebase_map_id = ?
          AND scan_status IN ('ready', 'unsupported')
          AND is_generated = 0
        ORDER BY path
        """,
        (codebase_map_id,),
    ).fetchall()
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
        conn.execute(
            """
            DELETE FROM code_summaries
            WHERE project_id = ? AND scope_type = ? AND scope_path = ?
            """,
            (codebase_map["project_id"], "code_file", file_row["path"]),
        )
        conn.execute(
            """
            INSERT INTO code_summaries
                (id, project_id, scope_type, scope_path, source_hash, summary, stub_ref,
                 dependencies, dependents, embedding_ref, generated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                codebase_map["project_id"],
                "code_file",
                file_row["path"],
                file_row["content_hash"],
                f"File embedding for {file_row['path']}",
                None,
                "[]",
                "[]",
                embedding_ref,
                timestamp,
            ),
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


def list_code_embeddings(conn: sqlite3.Connection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    codebase_map = _require_codebase_map(conn, codebase_map_id)
    rows = conn.execute(
        """
        SELECT *
        FROM code_summaries
        WHERE project_id = ?
          AND scope_type = 'code_file'
          AND embedding_ref IS NOT NULL
        ORDER BY scope_path
        """,
        (codebase_map["project_id"],),
    ).fetchall()
    return [_code_embedding_dict(row) for row in rows]


def mark_codebase_path_stale(
    conn: sqlite3.Connection,
    config: Config,
    *,
    project_id: str,
    path: str,
    actor: str = "operator",
) -> list[str]:
    target = Path(path)
    if not target.is_absolute():
        target = config.root / target
    target = target.resolve()
    timestamp = now()
    stale_map_ids: list[str] = []
    maps = conn.execute("SELECT * FROM codebase_maps WHERE project_id = ?", (project_id,)).fetchall()
    for row in maps:
        repo_root = Path(row["repo_path"]).resolve()
        try:
            relative_path = str(target.relative_to(repo_root))
        except ValueError:
            continue
        conn.execute(
            "UPDATE codebase_maps SET status = ?, updated_at = ? WHERE id = ?",
            ("stale", timestamp, row["id"]),
        )
        cursor = conn.execute(
            """
            UPDATE code_files
            SET scan_status = ?, updated_at = ?
            WHERE codebase_map_id = ? AND path = ?
            """,
            ("stale", timestamp, row["id"], relative_path),
        )
        record_event(
            conn,
            config,
            actor=actor,
            event_type="codebase_map.stale",
            target_type="codebase_map",
            target_id=row["id"],
            metadata={
                "project_id": project_id,
                "path": relative_path,
                "file_known": cursor.rowcount > 0,
            },
        )
        conn.execute(
            """
            DELETE FROM code_summaries
            WHERE project_id = ? AND scope_type = ? AND scope_path = ?
            """,
            (project_id, "code_file", relative_path),
        )
        stale_map_ids.append(row["id"])
    return stale_map_ids


def _require_codebase_map(conn: sqlite3.Connection, codebase_map_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM codebase_maps WHERE id = ?", (codebase_map_id,)).fetchone()
    if row is None:
        raise ValueError(f"codebase map not found: {codebase_map_id}")
    return row


def _require_project(conn: sqlite3.Connection, project_id: str) -> sqlite3.Row:
    row = conn.execute("SELECT * FROM projects WHERE id = ?", (project_id,)).fetchone()
    if row is None:
        raise ValueError(f"project not found: {project_id}")
    return row


def _inventory_files(repo_root: Path, ignored_paths: list[str]) -> list[Path]:
    files: list[Path] = []
    for path in repo_root.rglob("*"):
        if not path.is_file():
            continue
        relative_path = str(path.relative_to(repo_root))
        if any(_path_matches(relative_path, ignored_path) for ignored_path in ignored_paths):
            continue
        files.append(path)
    return sorted(files, key=lambda path: str(path.relative_to(repo_root)))


def _file_hash(path: Path) -> str:
    return hashlib.sha256(path.read_bytes()).hexdigest()


def _is_test_path(path: str, test_roots: list[str]) -> bool:
    if any(_path_matches(path, test_root) for test_root in test_roots):
        return True
    parts = Path(path).parts
    return "tests" in parts or Path(path).name.startswith("test_")


def _is_generated_path(path: str, generated_paths: list[str]) -> bool:
    return any(_path_matches(path, generated_path) for generated_path in generated_paths)


def _rule_paths(rules: list[dict[str, Any]], rule_type: str) -> set[str]:
    return {rule["path_pattern"] for rule in rules if rule["rule_type"] == rule_type}


def _normalize_rule_path(path_pattern: str) -> str:
    path = path_pattern.strip().strip("/")
    if not path:
        raise ValueError("path_pattern is required")
    if path.startswith("..") or "/../" in f"/{path}/":
        raise ValueError("path_pattern must not traverse outside repository")
    return path


def _path_matches(path: str, pattern: str) -> bool:
    normalized_path = path.strip("/")
    normalized_pattern = pattern.strip("/")
    return normalized_path == normalized_pattern or normalized_path.startswith(f"{normalized_pattern}/")


def _persist_symbols(
    conn: sqlite3.Connection,
    code_file_id: str,
    path: str,
    language: str,
    symbols: list[Any],
    source_hash: str,
    timestamp: str,
) -> None:
    parent_ids: dict[str, str] = {}
    pending = list(symbols)
    while pending:
        symbol = pending.pop(0)
        parent_symbol_id = parent_ids.get(symbol.parent_qualified_name) if symbol.parent_qualified_name else None
        if symbol.parent_qualified_name and parent_symbol_id is None:
            pending.append(symbol)
            if all(item.parent_qualified_name != symbol.parent_qualified_name for item in pending):
                symbol_id = _insert_symbol(conn, code_file_id, path, language, symbol, None, source_hash, timestamp)
                parent_ids[symbol.qualified_name] = symbol_id
            continue
        symbol_id = _insert_symbol(conn, code_file_id, path, language, symbol, parent_symbol_id, source_hash, timestamp)
        parent_ids[symbol.qualified_name] = symbol_id


def _insert_symbol(
    conn: sqlite3.Connection,
    code_file_id: str,
    path: str,
    language: str,
    symbol: Any,
    parent_symbol_id: str | None,
    source_hash: str,
    timestamp: str,
) -> str:
    symbol_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO code_symbols
            (id, code_file_id, path, language, symbol_type, name, qualified_name, signature,
             parent_symbol_id, line_start, line_end, visibility, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            symbol_id,
            code_file_id,
            path,
            language,
            symbol.symbol_type,
            symbol.name,
            symbol.qualified_name,
            symbol.signature,
            parent_symbol_id,
            symbol.line_start,
            symbol.line_end,
            symbol.visibility,
            timestamp,
        ),
    )
    _insert_symbol_descriptions(conn, symbol_id, symbol, source_hash, timestamp)
    return symbol_id


def _insert_symbol_descriptions(
    conn: sqlite3.Connection,
    symbol_id: str,
    symbol: Any,
    source_hash: str,
    timestamp: str,
) -> None:
    for description in getattr(symbol, "descriptions", []):
        conn.execute(
            """
            INSERT INTO symbol_descriptions
                (id, code_symbol_id, source_hash, description, source_type,
                 source_quality, metadata, generated_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                symbol_id,
                source_hash,
                description.description,
                description.source_type,
                description.source_quality,
                json.dumps(description.metadata, sort_keys=True),
                timestamp,
            ),
        )


def _candidate_symbols(
    conn: sqlite3.Connection,
    codebase_map_id: str,
    candidate_symbol_ids: list[str],
) -> list[sqlite3.Row]:
    if not candidate_symbol_ids:
        return []
    placeholders = ", ".join("?" for _ in candidate_symbol_ids)
    rows = conn.execute(
        f"""
        SELECT symbols.*, files.content_hash
        FROM code_symbols symbols
        JOIN code_files files ON files.id = symbols.code_file_id
        WHERE files.codebase_map_id = ?
          AND symbols.id IN ({placeholders})
        ORDER BY symbols.path, symbols.line_start, symbols.qualified_name
        """,
        [codebase_map_id, *candidate_symbol_ids],
    ).fetchall()
    found_ids = {row["id"] for row in rows}
    missing = [symbol_id for symbol_id in candidate_symbol_ids if symbol_id not in found_ids]
    if missing:
        raise ValueError(f"candidate symbols not found in codebase map: {', '.join(missing)}")
    return rows


def _symbol_description_prompt(symbol: sqlite3.Row) -> str:
    return "\n".join(
        [
            "Write one concise technical description for this code symbol.",
            "Use only the provided metadata. Do not invent behavior.",
            "Return plain text, one sentence if possible.",
            "",
            f"Path: {symbol['path']}",
            f"Language: {symbol['language']}",
            f"Symbol type: {symbol['symbol_type']}",
            f"Qualified name: {symbol['qualified_name']}",
            f"Signature: {symbol['signature'] or ''}",
            f"Visibility: {symbol['visibility'] or ''}",
            f"Line span: {symbol['line_start'] or ''}-{symbol['line_end'] or ''}",
        ]
    )


def _ensure_symbol_description_prompt_definition(conn: sqlite3.Connection) -> str:
    source_path = "builtin:code-symbol-description"
    version = "v1"
    existing = conn.execute(
        "SELECT id FROM prompt_definitions WHERE source_path = ? AND version = ?",
        (source_path, version),
    ).fetchone()
    if existing is not None:
        return existing["id"]
    prompt_id = str(uuid.uuid4())
    conn.execute(
        """
        INSERT INTO prompt_definitions
            (id, role, source_path, version, status, input_schema_ref, output_schema_ref,
             evaluation_status, notes, created_at)
        VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
        """,
        (
            prompt_id,
            "code_intelligence_symbol_description",
            source_path,
            version,
            "draft",
            None,
            None,
            "deterministic_contract",
            "Built-in prompt for lazy candidate symbol description generation.",
            now(),
        ),
    )
    return prompt_id


def _persist_dependency_edges(
    conn: sqlite3.Connection,
    codebase_map_id: str,
    edges: list[Any],
    python_module_index: dict[str, str],
    timestamp: str,
) -> None:
    for edge in edges:
        target_path = _resolve_dependency_target(edge, python_module_index)
        conn.execute(
            """
            INSERT INTO code_dependency_edges
                (id, codebase_map_id, source_path, target, target_path, dependency_type,
                 is_resolved, language, created_at)
            VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
            """,
            (
                str(uuid.uuid4()),
                codebase_map_id,
                edge.source_path,
                edge.target,
                target_path,
                edge.dependency_type,
                1 if target_path is not None else 0,
                edge.language,
                timestamp,
            ),
        )


def _resolve_dependency_target(edge: Any, python_module_index: dict[str, str]) -> str | None:
    if edge.language != "python" or edge.dependency_type != "import":
        return edge.target_path
    module_name = _resolve_python_module_name(edge.source_path, edge.target)
    if module_name is None:
        return None
    return python_module_index.get(module_name)


def _resolve_python_module_name(source_path: str, target: str) -> str | None:
    if not target.startswith("."):
        return target
    source_module = _python_module_name(source_path)
    if source_module is None:
        return None
    source_package = source_module if source_path.endswith("__init__.py") else source_module.rsplit(".", 1)[0]
    source_parts = source_package.split(".") if source_package else []
    dot_count = len(target) - len(target.lstrip("."))
    remainder = target[dot_count:]
    if dot_count > 1:
        if dot_count - 1 > len(source_parts):
            return None
        source_parts = source_parts[: -(dot_count - 1)]
    if remainder:
        source_parts.append(remainder)
    return ".".join(part for part in source_parts if part)


def _python_module_index(files: list[Path], repo_root: Path) -> dict[str, str]:
    modules: dict[str, str] = {}
    for path in files:
        if path.suffix != ".py":
            continue
        relative_path = str(path.relative_to(repo_root))
        module_name = _python_module_name(relative_path)
        if module_name is not None:
            modules[module_name] = relative_path
    return modules


def _python_module_name(path: str) -> str | None:
    relative = Path(path)
    if relative.suffix != ".py":
        return None
    if relative.name == "__init__.py":
        parts = relative.parent.parts
    else:
        parts = (*relative.parent.parts, relative.stem)
    if not parts:
        return None
    return ".".join(parts)


def _codebase_map_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "repo_path": row["repo_path"],
        "status": row["status"],
        "languages": json.loads(row["languages"]),
        "frameworks": json.loads(row["frameworks"]),
        "source_roots": json.loads(row["source_roots"]),
        "test_roots": json.loads(row["test_roots"]),
        "ignored_paths": json.loads(row["ignored_paths"]),
        "generated_paths": json.loads(row["generated_paths"]),
        "unsupported_paths": json.loads(row["unsupported_paths"]),
        "entry_points": json.loads(row["entry_points"]),
        "ownership_hints": json.loads(row["ownership_hints"]),
        "last_scan_at": row["last_scan_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _code_file_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "codebase_map_id": row["codebase_map_id"],
        "path": row["path"],
        "language": row["language"],
        "adapter": row["adapter"],
        "content_hash": row["content_hash"],
        "is_supported": bool(row["is_supported"]),
        "is_test": bool(row["is_test"]),
        "is_generated": bool(row["is_generated"]),
        "scan_status": row["scan_status"],
        "last_scanned_at": row["last_scanned_at"],
        "created_at": row["created_at"],
        "updated_at": row["updated_at"],
    }


def _code_symbol_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "code_file_id": row["code_file_id"],
        "path": row["path"],
        "language": row["language"],
        "symbol_type": row["symbol_type"],
        "name": row["name"],
        "qualified_name": row["qualified_name"],
        "signature": row["signature"],
        "parent_symbol_id": row["parent_symbol_id"],
        "line_start": row["line_start"],
        "line_end": row["line_end"],
        "visibility": row["visibility"],
        "created_at": row["created_at"],
    }


def _symbol_description_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "code_symbol_id": row["code_symbol_id"],
        "path": row["path"],
        "qualified_name": row["qualified_name"],
        "source_hash": row["source_hash"],
        "description": row["description"],
        "source_type": row["source_type"],
        "source_quality": row["source_quality"],
        "metadata": json.loads(row["metadata"]),
        "generated_at": row["generated_at"],
    }


def _code_dependency_edge_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "codebase_map_id": row["codebase_map_id"],
        "source_path": row["source_path"],
        "target": row["target"],
        "target_path": row["target_path"],
        "dependency_type": row["dependency_type"],
        "is_resolved": bool(row["is_resolved"]),
        "language": row["language"],
        "created_at": row["created_at"],
    }


def _code_mapping_rule_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "codebase_map_id": row["codebase_map_id"],
        "rule_type": row["rule_type"],
        "path_pattern": row["path_pattern"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
    }


def _code_embedding_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "project_id": row["project_id"],
        "scope_type": row["scope_type"],
        "scope_path": row["scope_path"],
        "source_hash": row["source_hash"],
        "summary": row["summary"],
        "stub_ref": row["stub_ref"],
        "dependencies": json.loads(row["dependencies"]),
        "dependents": json.loads(row["dependents"]),
        "embedding_ref": row["embedding_ref"],
        "generated_at": row["generated_at"],
    }
