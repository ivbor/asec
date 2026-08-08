from __future__ import annotations

from typing import Any

from .helpers import column_names


def apply(conn: Any) -> None:
    if "evaluation_status" in column_names(conn, "prompt_definitions"):
        conn.execute("ALTER TABLE prompt_definitions DROP COLUMN evaluation_status")
