SELECT_PROMPT_DEFINITION_BY_SOURCE_VERSION = """
SELECT * FROM prompt_definitions WHERE source_path = ? AND version = ?
"""

INSERT_PROMPT_DEFINITION = """
INSERT INTO prompt_definitions
    (id, role, source_path, version, status, input_schema_ref, output_schema_ref,
     notes, created_at)
VALUES (?, ?, ?, ?, ?, ?, ?, ?, ?)
"""

LIST_PROMPT_DEFINITIONS = "SELECT * FROM prompt_definitions ORDER BY role"

UPDATE_PROMPT_SCHEMA_REFS = """
UPDATE prompt_definitions
SET input_schema_ref = ?,
    output_schema_ref = ?
WHERE id = ?
"""
