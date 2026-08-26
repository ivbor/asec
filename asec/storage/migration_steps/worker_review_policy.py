from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from .helpers import add_missing_columns


def apply(conn: DatabaseConnection) -> None:
    """Add policy metadata to worker reviews created by older installations."""

    add_missing_columns(conn, "worker_reviews", {"policy_outcome": "TEXT NOT NULL DEFAULT '{}'"})
