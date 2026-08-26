from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.code_intelligence import (
    COUNT_CODEBASE_MAPS_NEEDING_SCAN,
    DELETE_CODE_DEPENDENCY_EDGES_BY_MAP,
    DELETE_CODE_FILES_BY_MAP,
    DELETE_CODE_SUMMARY_BY_SCOPE,
    DELETE_CODE_SYMBOLS_BY_FILE_ID,
    DELETE_SYMBOL_DESCRIPTIONS_BY_FILE_ID,
    INSERT_CODEBASE_MAP,
    INSERT_CODE_DEPENDENCY_EDGE,
    INSERT_CODE_FILE,
    INSERT_CODE_SUMMARY,
    INSERT_CODE_SYMBOL,
    INSERT_PROMPT_DEFINITION,
    INSERT_SYMBOL_DESCRIPTION,
    SELECT_APPROVED_TEAM_BOUNDARIES_FOR_PROJECT,
    SELECT_CANDIDATE_SYMBOLS_BY_IDS,
    SELECT_CODEBASE_MAP_BY_ID,
    SELECT_CODEBASE_MAP_ID_BY_PROJECT,
    SELECT_CODEBASE_MAPS,
    SELECT_CODEBASE_MAPS_BY_PROJECT,
    SELECT_CODE_DEPENDENCY_EDGES_BY_MAP,
    SELECT_CODE_FILE_EMBEDDINGS_BY_PROJECT,
    SELECT_CODE_FILE_IDS_BY_MAP,
    SELECT_CODE_FILES_BY_MAP,
    SELECT_CODE_SYMBOLS_BY_MAP,
    SELECT_CODE_MAPPING_RULE_ID,
    SELECT_CODE_MAPPING_RULES_BY_MAP,
    SELECT_EMBEDDABLE_CODE_FILES_BY_MAP,
    SELECT_CODE_INTELLIGENCE_WAIVERS_FOR_TASK,
    SELECT_PROJECT_REPO_PATH_BY_ID,
    SELECT_PROMPT_DEFINITION_BY_SOURCE_VERSION,
    SELECT_SYMBOL_DESCRIPTIONS_WITH_SYMBOLS_BY_MAP,
    SELECT_SYMBOL_DESCRIPTIONS_FOR_MAP,
    SELECT_SYMBOL_DESCRIPTION_BY_SYMBOL_HASH_TYPE,
    UPDATE_CODEBASE_MAP_SCAN_RESULT,
    UPDATE_CODEBASE_MAP_STATUS,
    UPDATE_CODE_FILE_SCAN_STATUS_BY_MAP_PATH,
    UPDATE_TASK_CONTEXT_BUNDLE,
    UPSERT_CODE_MAPPING_RULE,
)


def update_task_context_bundle(conn: DatabaseConnection, *, task_id: str, context_bundle_id: str, updated_at: str) -> None:
    conn.execute(UPDATE_TASK_CONTEXT_BUNDLE, (context_bundle_id, updated_at, task_id))


def get_project_repo_path(conn: DatabaseConnection, project_id: str) -> Any | None:
    return conn.execute(SELECT_PROJECT_REPO_PATH_BY_ID, (project_id,)).fetchone()


def get_codebase_map_id_for_project(conn: DatabaseConnection, project_id: str) -> Any | None:
    return conn.execute(SELECT_CODEBASE_MAP_ID_BY_PROJECT, (project_id,)).fetchone()


def insert_codebase_map(
    conn: DatabaseConnection,
    *,
    map_id: str,
    project_id: str,
    repo_path: str,
    status: str,
    languages_json: str,
    frameworks_json: str,
    source_roots_json: str,
    test_roots_json: str,
    ignored_paths_json: str,
    generated_paths_json: str,
    unsupported_paths_json: str,
    entry_points_json: str,
    ownership_hints_json: str,
    last_scan_at: str | None,
    created_at: str,
    updated_at: str,
) -> None:
    conn.execute(
        INSERT_CODEBASE_MAP,
        (
            map_id,
            project_id,
            repo_path,
            status,
            languages_json,
            frameworks_json,
            source_roots_json,
            test_roots_json,
            ignored_paths_json,
            generated_paths_json,
            unsupported_paths_json,
            entry_points_json,
            ownership_hints_json,
            last_scan_at,
            created_at,
            updated_at,
        ),
    )


def get_codebase_map(conn: DatabaseConnection, map_id: str) -> Any | None:
    return conn.execute(SELECT_CODEBASE_MAP_BY_ID, (map_id,)).fetchone()


def list_codebase_maps(conn: DatabaseConnection, *, project_id: str | None = None) -> list[Any]:
    if project_id is None:
        return list(conn.execute(SELECT_CODEBASE_MAPS).fetchall())
    return list(conn.execute(SELECT_CODEBASE_MAPS_BY_PROJECT, (project_id,)).fetchall())


def count_codebase_maps_needing_scan(conn: DatabaseConnection, *, project_id: str | None) -> int:
    clauses = ["status != 'ready'"]
    params: list[Any] = []
    if project_id is not None:
        clauses.append("project_id = ?")
        params.append(project_id)
    row = conn.execute(COUNT_CODEBASE_MAPS_NEEDING_SCAN.format(where=" AND ".join(clauses)), params).fetchone()
    return int(row["count"])


def list_code_file_ids_for_map(conn: DatabaseConnection, codebase_map_id: str) -> list[Any]:
    return list(conn.execute(SELECT_CODE_FILE_IDS_BY_MAP, (codebase_map_id,)).fetchall())


def clear_codebase_map_scan_rows(conn: DatabaseConnection, *, codebase_map_id: str, code_file_ids: list[str]) -> None:
    if code_file_ids:
        conn.executemany(DELETE_SYMBOL_DESCRIPTIONS_BY_FILE_ID, [(file_id,) for file_id in code_file_ids])
        conn.executemany(DELETE_CODE_SYMBOLS_BY_FILE_ID, [(file_id,) for file_id in code_file_ids])
    conn.execute(DELETE_CODE_DEPENDENCY_EDGES_BY_MAP, (codebase_map_id,))
    conn.execute(DELETE_CODE_FILES_BY_MAP, (codebase_map_id,))


def insert_code_file(
    conn: DatabaseConnection,
    *,
    code_file_id: str,
    codebase_map_id: str,
    path: str,
    language: str,
    adapter: str | None,
    content_hash: str,
    is_supported: bool,
    is_test: bool,
    is_generated: bool,
    scan_status: str,
    last_scanned_at: str,
    created_at: str,
    updated_at: str,
) -> None:
    conn.execute(
        INSERT_CODE_FILE,
        (
            code_file_id,
            codebase_map_id,
            path,
            language,
            adapter,
            content_hash,
            int(is_supported),
            int(is_test),
            int(is_generated),
            scan_status,
            last_scanned_at,
            created_at,
            updated_at,
        ),
    )


def insert_code_symbol(
    conn: DatabaseConnection,
    *,
    symbol_id: str,
    code_file_id: str,
    path: str,
    language: str,
    symbol_type: str,
    name: str,
    qualified_name: str,
    signature: str | None,
    parent_symbol_id: str | None,
    line_start: int | None,
    line_end: int | None,
    visibility: str | None,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_CODE_SYMBOL,
        (
            symbol_id,
            code_file_id,
            path,
            language,
            symbol_type,
            name,
            qualified_name,
            signature,
            parent_symbol_id,
            line_start,
            line_end,
            visibility,
            created_at,
        ),
    )


def insert_code_dependency_edge(
    conn: DatabaseConnection,
    *,
    edge_id: str,
    codebase_map_id: str,
    source_path: str,
    target: str,
    target_path: str | None,
    dependency_type: str,
    is_resolved: bool,
    language: str,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_CODE_DEPENDENCY_EDGE,
        (
            edge_id,
            codebase_map_id,
            source_path,
            target,
            target_path,
            dependency_type,
            int(is_resolved),
            language,
            created_at,
        ),
    )


def update_codebase_map_scan_result(
    conn: DatabaseConnection,
    *,
    codebase_map_id: str,
    status: str,
    languages_json: str,
    source_roots_json: str,
    test_roots_json: str,
    ignored_paths_json: str,
    generated_paths_json: str,
    unsupported_paths_json: str,
    last_scan_at: str,
    updated_at: str,
) -> None:
    conn.execute(
        UPDATE_CODEBASE_MAP_SCAN_RESULT,
        (
            status,
            languages_json,
            source_roots_json,
            test_roots_json,
            ignored_paths_json,
            generated_paths_json,
            unsupported_paths_json,
            last_scan_at,
            updated_at,
            codebase_map_id,
        ),
    )


def list_code_files(conn: DatabaseConnection, *, codebase_map_id: str) -> list[Any]:
    return list(conn.execute(SELECT_CODE_FILES_BY_MAP, (codebase_map_id,)).fetchall())


def list_code_symbols(conn: DatabaseConnection, *, codebase_map_id: str) -> list[Any]:
    return list(conn.execute(SELECT_CODE_SYMBOLS_BY_MAP, (codebase_map_id,)).fetchall())


def list_code_dependency_edges(conn: DatabaseConnection, *, codebase_map_id: str) -> list[Any]:
    return list(conn.execute(SELECT_CODE_DEPENDENCY_EDGES_BY_MAP, (codebase_map_id,)).fetchall())


def list_symbol_descriptions_with_symbols(conn: DatabaseConnection, *, codebase_map_id: str) -> list[Any]:
    return list(conn.execute(SELECT_SYMBOL_DESCRIPTIONS_WITH_SYMBOLS_BY_MAP, (codebase_map_id,)).fetchall())


def get_symbol_description_by_symbol_hash_type(
    conn: DatabaseConnection, *, code_symbol_id: str, source_hash: str, source_type: str
) -> Any | None:
    return conn.execute(
        SELECT_SYMBOL_DESCRIPTION_BY_SYMBOL_HASH_TYPE,
        (code_symbol_id, source_hash, source_type),
    ).fetchone()


def insert_symbol_description(
    conn: DatabaseConnection,
    *,
    description_id: str,
    code_symbol_id: str,
    source_hash: str,
    description: str,
    source_type: str,
    source_quality: str,
    metadata_json: str,
    generated_at: str,
) -> None:
    conn.execute(
        INSERT_SYMBOL_DESCRIPTION,
        (
            description_id,
            code_symbol_id,
            source_hash,
            description,
            source_type,
            source_quality,
            metadata_json,
            generated_at,
        ),
    )


def upsert_code_mapping_rule(
    conn: DatabaseConnection,
    *,
    rule_id: str,
    codebase_map_id: str,
    rule_type: str,
    path_pattern: str,
    created_by: str,
    created_at: str,
) -> None:
    conn.execute(UPSERT_CODE_MAPPING_RULE, (rule_id, codebase_map_id, rule_type, path_pattern, created_by, created_at))


def get_code_mapping_rule_id(conn: DatabaseConnection, *, codebase_map_id: str, rule_type: str, path_pattern: str) -> Any | None:
    return conn.execute(SELECT_CODE_MAPPING_RULE_ID, (codebase_map_id, rule_type, path_pattern)).fetchone()


def update_codebase_map_status(conn: DatabaseConnection, *, codebase_map_id: str, status: str, updated_at: str) -> None:
    conn.execute(UPDATE_CODEBASE_MAP_STATUS, (status, updated_at, codebase_map_id))


def update_code_file_scan_status(
    conn: DatabaseConnection,
    *,
    codebase_map_id: str,
    path: str,
    scan_status: str,
    updated_at: str,
) -> int:
    cursor = conn.execute(UPDATE_CODE_FILE_SCAN_STATUS_BY_MAP_PATH, (scan_status, updated_at, codebase_map_id, path))
    return cursor.rowcount


def list_code_mapping_rules(conn: DatabaseConnection, *, codebase_map_id: str) -> list[Any]:
    return list(conn.execute(SELECT_CODE_MAPPING_RULES_BY_MAP, (codebase_map_id,)).fetchall())


def list_embeddable_code_files(conn: DatabaseConnection, *, codebase_map_id: str) -> list[Any]:
    return list(conn.execute(SELECT_EMBEDDABLE_CODE_FILES_BY_MAP, (codebase_map_id,)).fetchall())


def replace_code_file_summary(
    conn: DatabaseConnection,
    *,
    summary_id: str,
    project_id: str,
    scope_path: str,
    source_hash: str,
    summary: str,
    embedding_ref: str,
    generated_at: str,
) -> None:
    delete_code_file_summary(conn, project_id=project_id, scope_path=scope_path)
    conn.execute(
        INSERT_CODE_SUMMARY,
        (
            summary_id,
            project_id,
            "code_file",
            scope_path,
            source_hash,
            summary,
            None,
            "[]",
            "[]",
            embedding_ref,
            generated_at,
        ),
    )


def delete_code_file_summary(conn: DatabaseConnection, *, project_id: str, scope_path: str) -> int:
    cursor = conn.execute(DELETE_CODE_SUMMARY_BY_SCOPE, (project_id, "code_file", scope_path))
    return cursor.rowcount


def list_code_file_embeddings(conn: DatabaseConnection, *, project_id: str) -> list[Any]:
    return list(conn.execute(SELECT_CODE_FILE_EMBEDDINGS_BY_PROJECT, (project_id,)).fetchall())


def list_candidate_symbols(conn: DatabaseConnection, *, codebase_map_id: str, candidate_symbol_ids: list[str]) -> list[Any]:
    if not candidate_symbol_ids:
        return []
    placeholders = ", ".join("?" for _ in candidate_symbol_ids)
    query = SELECT_CANDIDATE_SYMBOLS_BY_IDS.format(placeholders=placeholders)
    return list(conn.execute(query, [codebase_map_id, *candidate_symbol_ids]).fetchall())


def get_prompt_definition(conn: DatabaseConnection, *, source_path: str, version: str) -> Any | None:
    return conn.execute(SELECT_PROMPT_DEFINITION_BY_SOURCE_VERSION, (source_path, version)).fetchone()


def insert_prompt_definition(
    conn: DatabaseConnection,
    *,
    prompt_id: str,
    role: str,
    source_path: str,
    version: str,
    status: str,
    input_schema_ref: str | None,
    output_schema_ref: str | None,
    notes: str | None,
    created_at: str,
) -> None:
    conn.execute(
        INSERT_PROMPT_DEFINITION,
        (
            prompt_id,
            role,
            source_path,
            version,
            status,
            input_schema_ref,
            output_schema_ref,
            notes,
            created_at,
        ),
    )


def list_code_intelligence_waivers_for_task(conn: DatabaseConnection, task_id: str) -> list[Any]:
    return list(conn.execute(SELECT_CODE_INTELLIGENCE_WAIVERS_FOR_TASK, (task_id,)).fetchall())


def list_approved_team_boundaries_for_project(conn: DatabaseConnection, project_id: str) -> list[Any]:
    return list(conn.execute(SELECT_APPROVED_TEAM_BOUNDARIES_FOR_PROJECT, (project_id,)).fetchall())


def list_symbol_descriptions_for_map(conn: DatabaseConnection, codebase_map_id: str) -> list[Any]:
    return list(conn.execute(SELECT_SYMBOL_DESCRIPTIONS_FOR_MAP, (codebase_map_id,)).fetchall())
