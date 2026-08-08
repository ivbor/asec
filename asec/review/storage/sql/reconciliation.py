INSERT_RECONCILIATION_PROPOSAL = """
INSERT INTO reconciliation_proposals
    (id, failure_report_id, sprint_task_candidate_id, created_at)
VALUES (?, ?, ?, ?)
"""

SELECT_RECONCILIATION_PROPOSAL_BY_FAILURE_REPORT = """
SELECT sprint_task_candidate_id
FROM reconciliation_proposals
WHERE failure_report_id = ?
"""

SELECT_RECONCILIATION_PROPOSALS_BASE = "SELECT * FROM reconciliation_proposals"
