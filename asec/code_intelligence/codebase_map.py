from __future__ import annotations

from asec.storage.types import DatabaseConnection

import asyncio
import inspect
import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from asec.code_intelligence.codebase_scanning import (
    GENERATED_DIRS,
    IGNORED_DIRS,
    MAPPING_RULE_TYPES,
    file_hash,
    inventory_files,
    is_generated_path,
    is_test_path,
    normalize_rule_path,
    persist_dependency_edges,
    python_module_index,
    rule_paths,
)
from asec.code_intelligence.codebase_symbols import persist_symbols
from asec.code_intelligence.codebase_views import (
    code_dependency_edge_dict,
    code_file_dict,
    code_mapping_rule_dict,
    code_symbol_dict,
    codebase_map_dict,
    symbol_description_dict,
)
from asec.monitoring.artifacts import now
from asec.monitoring.audit import record_event
from asec.runtime.config import Config
from asec.code_intelligence.ctags import SymbolProvider
from asec.code_intelligence.detector import AdapterRegistry
from asec.code_intelligence.symbol_providers import symbol_provider_from_config
from asec.code_intelligence.storage.repositories import code_intelligence as code_intelligence_repo
from asec.control.storage.repositories.tasks import project_exists
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event


def create_empty_codebase_map(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str,
    repo_path: str,
    actor: str = "operator",
) -> str:
    _require_project(conn, project_id)
    existing = code_intelligence_repo.get_codebase_map_id_for_project(conn, project_id)
    if existing is not None:
        return existing["id"]
    map_id = str(uuid.uuid4())
    timestamp = now()
    resolved_repo_path = str(Path(repo_path).resolve())
    code_intelligence_repo.insert_codebase_map(
        conn,
        map_id=map_id,
        project_id=project_id,
        repo_path=resolved_repo_path,
        status="empty",
        languages_json="[]",
        frameworks_json="[]",
        source_roots_json="[]",
        test_roots_json="[]",
        ignored_paths_json="[]",
        generated_paths_json="[]",
        unsupported_paths_json="[]",
        entry_points_json="[]",
        ownership_hints_json="[]",
        last_scan_at=None,
        created_at=timestamp,
        updated_at=timestamp,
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


def get_codebase_map(conn: DatabaseConnection, map_id: str) -> dict[str, Any]:
    row = code_intelligence_repo.get_codebase_map(conn, map_id)
    if row is None:
        raise ValueError(f"codebase map not found: {map_id}")
    return codebase_map_dict(row)


def list_codebase_maps(conn: DatabaseConnection, *, project_id: str | None = None) -> list[dict[str, Any]]:
    rows = code_intelligence_repo.list_codebase_maps(conn, project_id=project_id)
    return [codebase_map_dict(row) for row in rows]


def scan_codebase_map(
    conn: DatabaseConnection,
    config: Config,
    map_id: str,
    *,
    actor: str = "operator",
    registry: AdapterRegistry | None = None,
    symbol_provider: SymbolProvider | None = None,
) -> dict[str, Any]:
    return asyncio.run(
        scan_codebase_map_async(
            conn,
            config,
            map_id,
            actor=actor,
            registry=registry,
            symbol_provider=symbol_provider,
        )
    )


async def scan_codebase_map_async(
    conn: DatabaseConnection,
    config: Config,
    map_id: str,
    *,
    actor: str = "operator",
    registry: AdapterRegistry | None = None,
    symbol_provider: SymbolProvider | None = None,
) -> dict[str, Any]:
    row = code_intelligence_repo.get_codebase_map(conn, map_id)
    if row is None:
        raise ValueError(f"codebase map not found: {map_id}")
    repo_root = Path(row["repo_path"]).resolve()
    if not repo_root.exists() or not repo_root.is_dir():
        raise ValueError(f"codebase map repo path is not a directory: {repo_root}")
    detector = registry or AdapterRegistry()
    configured_symbol_provider = symbol_provider or symbol_provider_from_config(config)
    provider_available = configured_symbol_provider is not None and await _is_symbol_provider_available(configured_symbol_provider)
    timestamp = now()
    rules = list_code_mapping_rules(conn, codebase_map_id=map_id)
    ignored_paths = sorted(IGNORED_DIRS | rule_paths(rules, "ignore"))
    generated_paths = sorted(GENERATED_DIRS | rule_paths(rules, "generated"))
    source_roots = sorted(rule_paths(rules, "source_root"))
    test_roots = sorted(rule_paths(rules, "test_root"))
    files = inventory_files(repo_root, ignored_paths)
    module_index = python_module_index(files, repo_root)
    unsupported_paths: list[str] = []
    languages: set[str] = set()
    existing_file_ids = [
        file_row["id"]
        for file_row in code_intelligence_repo.list_code_file_ids_for_map(conn, map_id)
    ]
    code_intelligence_repo.clear_codebase_map_scan_rows(
        conn,
        codebase_map_id=map_id,
        code_file_ids=existing_file_ids,
    )
    for path in files:
        relative_path = str(path.relative_to(repo_root))
        detection = detector.detect_file(path, repo_root)
        if detection.supported:
            languages.add(detection.language)
        else:
            unsupported_paths.append(relative_path)
        code_file_id = str(uuid.uuid4())
        content_hash = file_hash(path)
        code_intelligence_repo.insert_code_file(
            conn,
            code_file_id=code_file_id,
            codebase_map_id=map_id,
            path=relative_path,
            language=detection.language,
            adapter=detection.adapter_name,
            content_hash=content_hash,
            is_supported=detection.supported,
            is_test=is_test_path(relative_path, test_roots),
            is_generated=is_generated_path(relative_path, generated_paths),
            scan_status="ready" if detection.supported else "unsupported",
            last_scanned_at=timestamp,
            created_at=timestamp,
            updated_at=timestamp,
        )
        if detection.supported:
            adapter = detector.adapter_for_file(path, repo_root)
            if adapter is not None:
                content = path.read_text(encoding="utf-8")
                symbols = (
                    await _extract_symbols(configured_symbol_provider, path, repo_root=repo_root)
                    if provider_available
                    else adapter.extract_symbols(path, content)
                )
                persist_symbols(
                    conn,
                    code_file_id,
                    relative_path,
                    detection.language,
                    symbols,
                    content_hash,
                    timestamp,
                )
                persist_dependency_edges(
                    conn,
                    code_intelligence_repo,
                    codebase_map_id=map_id,
                    edges=adapter.extract_dependencies(path, content, source_path=relative_path),
                    python_module_index=module_index,
                    timestamp=timestamp,
                )
    project_detections = detector.detect_project(repo_root)
    languages.update(detection.language for detection in project_detections if detection.supported)
    code_intelligence_repo.update_codebase_map_scan_result(
        conn,
        codebase_map_id=map_id,
        status="ready",
        languages_json=json.dumps(sorted(languages)),
        source_roots_json=json.dumps(source_roots),
        test_roots_json=json.dumps(test_roots),
        ignored_paths_json=json.dumps(ignored_paths),
        generated_paths_json=json.dumps(generated_paths),
        unsupported_paths_json=json.dumps(sorted(unsupported_paths)),
        last_scan_at=timestamp,
        updated_at=timestamp,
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
    record_trace_event(
        conn,
        TraceEventCreate(
            event_type="code_intelligence.map.scanned",
            actor=actor,
            source="code_intelligence.scan",
            summary=f"Codebase map scanned {len(files)} files",
            context=TraceContext(project_id=row["project_id"]),
            target_type="codebase_map",
            target_id=map_id,
            status="ready",
            metadata={
                "project_id": row["project_id"],
                "repo_path": str(repo_root),
                "file_count": len(files),
                "languages": sorted(languages),
                "unsupported_count": len(unsupported_paths),
                "symbol_provider": configured_symbol_provider.__class__.__name__ if configured_symbol_provider else None,
                "symbol_provider_available": provider_available,
            },
        ),
    )
    return {
        "codebase_map_id": map_id,
        "file_count": len(files),
        "languages": sorted(languages),
        "unsupported_paths": sorted(unsupported_paths),
    }


async def _is_symbol_provider_available(provider: SymbolProvider) -> bool:
    result = provider.is_available()
    if inspect.isawaitable(result):
        return bool(await result)
    return bool(result)


async def _extract_symbols(provider: SymbolProvider, path: Path, *, repo_root: Path) -> list[Any]:
    result = provider.extract_symbols(path, repo_root=repo_root)
    if inspect.isawaitable(result):
        return await result
    return result


def list_code_files(conn: DatabaseConnection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    rows = code_intelligence_repo.list_code_files(conn, codebase_map_id=codebase_map_id)
    return [code_file_dict(row) for row in rows]


def list_code_symbols(conn: DatabaseConnection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    rows = code_intelligence_repo.list_code_symbols(conn, codebase_map_id=codebase_map_id)
    return [code_symbol_dict(row) for row in rows]


def list_symbol_descriptions(conn: DatabaseConnection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    rows = code_intelligence_repo.list_symbol_descriptions_with_symbols(conn, codebase_map_id=codebase_map_id)
    return [symbol_description_dict(row) for row in rows]


def list_code_dependency_edges(conn: DatabaseConnection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    rows = code_intelligence_repo.list_code_dependency_edges(conn, codebase_map_id=codebase_map_id)
    return [code_dependency_edge_dict(row) for row in rows]


def add_code_mapping_rule(
    conn: DatabaseConnection,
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
    normalized_path = normalize_rule_path(path_pattern)
    rule_id = str(uuid.uuid4())
    timestamp = now()
    code_intelligence_repo.upsert_code_mapping_rule(
        conn,
        rule_id=rule_id,
        codebase_map_id=codebase_map_id,
        rule_type=rule_type,
        path_pattern=normalized_path,
        created_by=actor,
        created_at=timestamp,
    )
    row = code_intelligence_repo.get_code_mapping_rule_id(
        conn,
        codebase_map_id=codebase_map_id,
        rule_type=rule_type,
        path_pattern=normalized_path,
    )
    code_intelligence_repo.update_codebase_map_status(
        conn,
        codebase_map_id=codebase_map_id,
        status="stale",
        updated_at=timestamp,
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


def list_code_mapping_rules(conn: DatabaseConnection, *, codebase_map_id: str) -> list[dict[str, Any]]:
    rows = code_intelligence_repo.list_code_mapping_rules(conn, codebase_map_id=codebase_map_id)
    return [code_mapping_rule_dict(row) for row in rows]


def mark_codebase_path_stale(
    conn: DatabaseConnection,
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
    maps = code_intelligence_repo.list_codebase_maps(conn, project_id=project_id)
    for row in maps:
        repo_root = Path(row["repo_path"]).resolve()
        try:
            relative_path = str(target.relative_to(repo_root))
        except ValueError:
            continue
        code_intelligence_repo.update_codebase_map_status(
            conn,
            codebase_map_id=row["id"],
            status="stale",
            updated_at=timestamp,
        )
        updated_files = code_intelligence_repo.update_code_file_scan_status(
            conn,
            codebase_map_id=row["id"],
            path=relative_path,
            scan_status="stale",
            updated_at=timestamp,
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
                "file_known": updated_files > 0,
            },
        )
        code_intelligence_repo.delete_code_file_summary(
            conn,
            project_id=project_id,
            scope_path=relative_path,
        )
        stale_map_ids.append(row["id"])
    return stale_map_ids


def _require_codebase_map(conn: DatabaseConnection, codebase_map_id: str) -> sqlite3.Row:
    row = code_intelligence_repo.get_codebase_map(conn, codebase_map_id)
    if row is None:
        raise ValueError(f"codebase map not found: {codebase_map_id}")
    return row


def _require_project(conn: DatabaseConnection, project_id: str) -> sqlite3.Row:
    if not project_exists(conn, project_id):
        raise ValueError(f"project not found: {project_id}")
