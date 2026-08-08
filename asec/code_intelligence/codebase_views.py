from __future__ import annotations

import json
import sqlite3
from typing import Any


def codebase_map_dict(row: sqlite3.Row) -> dict[str, Any]:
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


def code_file_dict(row: sqlite3.Row) -> dict[str, Any]:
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


def code_symbol_dict(row: sqlite3.Row) -> dict[str, Any]:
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


def symbol_description_dict(row: sqlite3.Row) -> dict[str, Any]:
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


def code_dependency_edge_dict(row: sqlite3.Row) -> dict[str, Any]:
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


def code_mapping_rule_dict(row: sqlite3.Row) -> dict[str, Any]:
    return {
        "id": row["id"],
        "codebase_map_id": row["codebase_map_id"],
        "rule_type": row["rule_type"],
        "path_pattern": row["path_pattern"],
        "created_by": row["created_by"],
        "created_at": row["created_at"],
    }


def code_embedding_dict(row: sqlite3.Row) -> dict[str, Any]:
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
