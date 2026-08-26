from __future__ import annotations

from asec.storage.types import DatabaseConnection

from typing import Any

from ..sql.reconciliation import (
    INSERT_RECONCILIATION_PROPOSAL,
    SELECT_RECONCILIATION_PROPOSAL_BY_FAILURE_REPORT,
    SELECT_RECONCILIATION_PROPOSALS_BASE,
)


def get_reconciliation_proposal_by_failure_report(conn: DatabaseConnection, failure_report_id: str) -> Any | None:
    return conn.execute(SELECT_RECONCILIATION_PROPOSAL_BY_FAILURE_REPORT, (failure_report_id,)).fetchone()


def insert_reconciliation_proposal(
    conn: DatabaseConnection,
    *,
    proposal_id: str,
    failure_report_id: str,
    sprint_task_candidate_id: str,
    created_at: str,
) -> None:
    conn.execute(INSERT_RECONCILIATION_PROPOSAL, (proposal_id, failure_report_id, sprint_task_candidate_id, created_at))


def list_reconciliation_proposals(conn: DatabaseConnection, *, clauses: list[str], params: list[str]) -> list[Any]:
    where = f"WHERE {' AND '.join(clauses)}" if clauses else ""
    return list(conn.execute(f"{SELECT_RECONCILIATION_PROPOSALS_BASE} {where} ORDER BY created_at", params).fetchall())
