SELECT_OTHER_WORKER_RUN_IDS_FOR_PROJECT = """
SELECT id
FROM worker_runs
WHERE project_id = ? AND id != ?
ORDER BY started_at DESC
"""

SELECT_SPRINT_TASK_CANDIDATES_FOR_PROJECT = """
SELECT *
FROM sprint_task_candidates
WHERE project_id = ?
ORDER BY created_at DESC
"""

SELECT_WORKER_BLOCKER_FOLLOW_UP_BY_CANDIDATE = """
SELECT sprint_task_candidate_id
FROM worker_blocker_follow_up_task_candidates
WHERE worker_run_id = ? AND sprint_task_candidate_id = ?
"""

SELECT_WORKER_BLOCKER_FOLLOW_UP_BY_KEY = """
SELECT sprint_task_candidate_id
FROM worker_blocker_follow_up_task_candidates
WHERE worker_run_id = ? AND blocker_key = ?
"""

INSERT_WORKER_BLOCKER_FOLLOW_UP = """
INSERT INTO worker_blocker_follow_up_task_candidates
    (id, worker_run_id, sprint_task_candidate_id, blocker_key, created_at)
VALUES (?, ?, ?, ?, ?)
"""

SELECT_WORKER_BLOCKER_FOLLOW_UP_CANDIDATE_FOR_RUN = """
SELECT candidates.*
FROM worker_blocker_follow_up_task_candidates links
JOIN sprint_task_candidates candidates ON candidates.id = links.sprint_task_candidate_id
WHERE links.worker_run_id = ?
ORDER BY links.created_at
LIMIT 1
"""
