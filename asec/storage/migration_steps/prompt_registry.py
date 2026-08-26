from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from .helpers import column_names


def apply(conn: DatabaseConnection) -> None:
    if "evaluation_status" in column_names(conn, "prompt_definitions"):
        conn.execute("ALTER TABLE prompt_definitions DROP COLUMN evaluation_status")
