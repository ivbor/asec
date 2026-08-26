from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3

from .helpers import column_names, execute_schema_statement, execute_schema_tables, schema_table_statement


TABLES = [
    "codebase_maps",
    "code_files",
    "code_symbols",
    "symbol_descriptions",
    "code_dependency_edges",
    "code_mapping_rules",
]


def apply(conn: DatabaseConnection) -> None:
    execute_schema_tables(conn, TABLES)
    migrate_symbol_descriptions_source_quality(conn)


def migrate_symbol_descriptions_source_quality(conn: DatabaseConnection) -> None:
    columns = column_names(conn, "symbol_descriptions")
    if "confidence" not in columns:
        return
    conn.execute("ALTER TABLE symbol_descriptions RENAME TO symbol_descriptions_legacy")
    execute_schema_statement(conn, schema_table_statement("symbol_descriptions"))
    conn.execute(
        """
        INSERT INTO symbol_descriptions
            (id, code_symbol_id, source_hash, description, source_type,
             source_quality, metadata, generated_at)
        SELECT id, code_symbol_id, source_hash, description, source_type,
               CASE
                   WHEN source_type = 'docstring' THEN 'formal'
                   WHEN source_type = 'comment' THEN 'conventional'
                   ELSE 'generated'
               END,
               metadata, generated_at
        FROM symbol_descriptions_legacy
        """
    )
    conn.execute("DROP TABLE symbol_descriptions_legacy")
