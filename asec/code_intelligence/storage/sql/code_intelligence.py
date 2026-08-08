UPDATE_TASK_CONTEXT_BUNDLE = "UPDATE tasks SET context_bundle_id = ?, updated_at = ? WHERE id = ?"

SELECT_PROJECT_REPO_PATH_BY_ID = "SELECT repo_path FROM projects WHERE id = ?"

SELECT_CODEBASE_MAP_ID_BY_PROJECT = "SELECT id FROM codebase_maps WHERE project_id = ?"

INSERT_CODEBASE_MAP = """
INSERT INTO codebase_maps
    (id, project_id, repo_path, status, languages, frameworks, source_roots,
     test_roots, ignored_paths, generated_paths, unsupported_paths, entry_points,
     ownership_hints, last_scan_at, created_at, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_CODEBASE_MAP_BY_ID = "SELECT * FROM codebase_maps WHERE id = ?"

SELECT_CODEBASE_MAPS = "SELECT * FROM codebase_maps ORDER BY created_at DESC"

SELECT_CODEBASE_MAPS_BY_PROJECT = "SELECT * FROM codebase_maps WHERE project_id = ? ORDER BY created_at DESC"

COUNT_CODEBASE_MAPS_NEEDING_SCAN = "SELECT COUNT(*) AS count FROM codebase_maps WHERE {where}"

SELECT_CODE_FILE_IDS_BY_MAP = "SELECT id FROM code_files WHERE codebase_map_id = ?"

DELETE_SYMBOL_DESCRIPTIONS_BY_FILE_ID = """
DELETE FROM symbol_descriptions
WHERE code_symbol_id IN (SELECT id FROM code_symbols WHERE code_file_id = ?)
"""

DELETE_CODE_SYMBOLS_BY_FILE_ID = "DELETE FROM code_symbols WHERE code_file_id = ?"

DELETE_CODE_DEPENDENCY_EDGES_BY_MAP = "DELETE FROM code_dependency_edges WHERE codebase_map_id = ?"

DELETE_CODE_FILES_BY_MAP = "DELETE FROM code_files WHERE codebase_map_id = ?"

INSERT_CODE_FILE = """
INSERT INTO code_files
    (id, codebase_map_id, path, language, adapter, content_hash, is_supported,
     is_test, is_generated, scan_status, last_scanned_at, created_at, updated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

INSERT_CODE_SYMBOL = """
INSERT INTO code_symbols
    (id, code_file_id, path, language, symbol_type, name, qualified_name, signature,
     parent_symbol_id, line_start, line_end, visibility, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

INSERT_CODE_DEPENDENCY_EDGE = """
INSERT INTO code_dependency_edges
    (id, codebase_map_id, source_path, target, target_path, dependency_type,
     is_resolved, language, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

UPDATE_CODEBASE_MAP_SCAN_RESULT = """
UPDATE codebase_maps
SET status = ?, languages = ?, source_roots = ?, test_roots = ?,
    ignored_paths = ?, generated_paths = ?,
    unsupported_paths = ?, last_scan_at = ?, updated_at = ?
WHERE id = ?
"""

SELECT_CODE_FILES_BY_MAP = "SELECT * FROM code_files WHERE codebase_map_id = ? ORDER BY path"

SELECT_CODE_SYMBOLS_BY_MAP = """
SELECT symbols.*
FROM code_symbols symbols
JOIN code_files files ON files.id = symbols.code_file_id
WHERE files.codebase_map_id = ?
ORDER BY symbols.path, symbols.line_start, symbols.qualified_name
"""

SELECT_CODE_DEPENDENCY_EDGES_BY_MAP = """
SELECT *
FROM code_dependency_edges
WHERE codebase_map_id = ?
ORDER BY source_path, target
"""

SELECT_SYMBOL_DESCRIPTIONS_WITH_SYMBOLS_BY_MAP = """
SELECT descriptions.*, symbols.path, symbols.qualified_name
FROM symbol_descriptions descriptions
JOIN code_symbols symbols ON symbols.id = descriptions.code_symbol_id
JOIN code_files files ON files.id = symbols.code_file_id
WHERE files.codebase_map_id = ?
ORDER BY symbols.path, symbols.line_start, symbols.qualified_name, descriptions.source_type
"""

SELECT_SYMBOL_DESCRIPTION_BY_SYMBOL_HASH_TYPE = """
SELECT id
FROM symbol_descriptions
WHERE code_symbol_id = ? AND source_hash = ? AND source_type = ?
"""

INSERT_SYMBOL_DESCRIPTION = """
INSERT INTO symbol_descriptions
    (id, code_symbol_id, source_hash, description, source_type,
     source_quality, metadata, generated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?)
"""

UPSERT_CODE_MAPPING_RULE = """
INSERT INTO code_mapping_rules
    (id, codebase_map_id, rule_type, path_pattern, created_by, created_at)
VALUES (?, ?, ?, ?, ?, ?)
ON CONFLICT(codebase_map_id, rule_type, path_pattern) DO UPDATE SET
    created_by = excluded.created_by,
    created_at = excluded.created_at
"""

SELECT_CODE_MAPPING_RULE_ID = """
SELECT id FROM code_mapping_rules
WHERE codebase_map_id = ? AND rule_type = ? AND path_pattern = ?
"""

UPDATE_CODEBASE_MAP_STATUS = "UPDATE codebase_maps SET status = ?, updated_at = ? WHERE id = ?"

UPDATE_CODE_FILE_SCAN_STATUS_BY_MAP_PATH = """
UPDATE code_files
SET scan_status = ?, updated_at = ?
WHERE codebase_map_id = ? AND path = ?
"""

SELECT_CODE_MAPPING_RULES_BY_MAP = """
SELECT *
FROM code_mapping_rules
WHERE codebase_map_id = ?
ORDER BY rule_type, path_pattern
"""

SELECT_EMBEDDABLE_CODE_FILES_BY_MAP = """
SELECT *
FROM code_files
WHERE codebase_map_id = ?
  AND scan_status IN ('ready', 'unsupported')
  AND is_generated = 0
ORDER BY path
"""

DELETE_CODE_SUMMARY_BY_SCOPE = """
DELETE FROM code_summaries
WHERE project_id = ? AND scope_type = ? AND scope_path = ?
"""

INSERT_CODE_SUMMARY = """
INSERT INTO code_summaries
    (id, project_id, scope_type, scope_path, source_hash, summary, stub_ref,
     dependencies, dependents, embedding_ref, generated_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_CODE_FILE_EMBEDDINGS_BY_PROJECT = """
SELECT *
FROM code_summaries
WHERE project_id = ?
  AND scope_type = 'code_file'
  AND embedding_ref IS NOT NULL
ORDER BY scope_path
"""

SELECT_CANDIDATE_SYMBOLS_BY_IDS = """
SELECT symbols.*, files.content_hash
FROM code_symbols symbols
JOIN code_files files ON files.id = symbols.code_file_id
WHERE files.codebase_map_id = ?
  AND symbols.id IN ({placeholders})
ORDER BY symbols.path, symbols.line_start, symbols.qualified_name
"""

SELECT_PROMPT_DEFINITION_BY_SOURCE_VERSION = """
SELECT id FROM prompt_definitions WHERE source_path = ? AND version = ?
"""

INSERT_PROMPT_DEFINITION = """
INSERT INTO prompt_definitions
    (id, role, source_path, version, status, input_schema_ref, output_schema_ref,
     notes, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

SELECT_CODE_INTELLIGENCE_WAIVERS_FOR_TASK = """
SELECT *
FROM approvals
WHERE target_type = 'code_intelligence_waiver'
  AND target_id = ?
  AND decision = 'approved'
ORDER BY created_at DESC
"""

SELECT_APPROVED_TEAM_BOUNDARIES_FOR_PROJECT = """
SELECT boundaries.*, packages.id AS architecture_package_id
FROM team_boundaries boundaries
JOIN architecture_packages packages ON packages.id = boundaries.architecture_package_id
WHERE packages.project_id = ?
  AND packages.status = 'approved'
ORDER BY boundaries.created_at, boundaries.name
"""

SELECT_SYMBOL_DESCRIPTIONS_FOR_MAP = """
SELECT symbols.qualified_name, symbols.path, descriptions.description, descriptions.source_type,
       descriptions.source_quality, descriptions.metadata
FROM symbol_descriptions descriptions
JOIN code_symbols symbols ON symbols.id = descriptions.code_symbol_id
JOIN code_files files ON files.id = symbols.code_file_id
WHERE files.codebase_map_id = ?
ORDER BY symbols.path, symbols.qualified_name, descriptions.source_type
"""
