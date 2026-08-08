from __future__ import annotations

from asec.storage.postgres import PostgresConnection, _prepare_schema, _split_sql_script, _translate_placeholders


def test_postgres_schema_preparation_removes_sqlite_pragmas() -> None:
    script = "PRAGMA foreign_keys = ON;\nCREATE TABLE example (id TEXT PRIMARY KEY);\n"

    assert _prepare_schema(script) == "CREATE TABLE example (id TEXT PRIMARY KEY);"


def test_postgres_schema_preparation_removes_inline_foreign_keys() -> None:
    script = """
CREATE TABLE child (
    id TEXT PRIMARY KEY,
    parent_id TEXT NOT NULL,
    FOREIGN KEY(parent_id) REFERENCES parent(id)
);
"""

    assert _prepare_schema(script).strip() == "\n".join(
        [
            "CREATE TABLE child (",
            "    id TEXT PRIMARY KEY,",
            "    parent_id TEXT NOT NULL",
            ");",
        ]
    )


def test_postgres_placeholder_translation_preserves_question_marks_inside_literals() -> None:
    query = "SELECT * FROM tasks WHERE id = ? AND title = 'Why?' AND note = 'It''s ok?'"

    assert _translate_placeholders(query) == "SELECT * FROM tasks WHERE id = %s AND title = 'Why?' AND note = 'It''s ok?'"


def test_postgres_placeholder_translation_escapes_literal_percent_signs() -> None:
    query = "SELECT key FROM locks WHERE key LIKE 'worker:path:%' AND owner = ?"

    assert _translate_placeholders(query) == "SELECT key FROM locks WHERE key LIKE 'worker:path:%%' AND owner = %s"


def test_postgres_placeholder_translation_keeps_rewritten_metadata_placeholders() -> None:
    query = "SELECT table_name AS name FROM information_schema.tables WHERE table_name IN (?, ?)"

    assert _translate_placeholders(query) == "SELECT table_name AS name FROM information_schema.tables WHERE table_name IN (%s, %s)"


def test_postgres_script_split_preserves_semicolons_inside_literals() -> None:
    script = "CREATE TABLE a (text TEXT DEFAULT 'a;b');\nCREATE TABLE b (id TEXT);"

    assert _split_sql_script(script) == [
        "CREATE TABLE a (text TEXT DEFAULT 'a;b')",
        "CREATE TABLE b (id TEXT)",
    ]


def test_postgres_execute_schema_uses_schema_preparation() -> None:
    class RawConnection:
        def __init__(self) -> None:
            self.queries = []

        def execute(self, query, params=()):
            self.queries.append((query, params))

    raw = RawConnection()
    conn = PostgresConnection(raw)

    conn.execute_schema(
        """
        CREATE TABLE child (
            id TEXT PRIMARY KEY,
            parent_id TEXT NOT NULL,
            FOREIGN KEY(parent_id) REFERENCES parent(id)
        );
        """
    )

    assert raw.queries == [
        (
            "CREATE TABLE child (\n            id TEXT PRIMARY KEY,\n            parent_id TEXT NOT NULL\n        )",
            (),
        )
    ]
