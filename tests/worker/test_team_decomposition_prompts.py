import json
import sqlite3

from asec.worker.team_decomposition_parser import parse_model_decomposition
from asec.worker.team_decomposition_prompts import replan_decomposition_prompt


def _parent_task() -> sqlite3.Row:
    conn = sqlite3.connect(":memory:")
    try:
        conn.row_factory = sqlite3.Row
        conn.execute(
            "CREATE TABLE tasks (id TEXT, title TEXT, goal TEXT, owner_role TEXT, owned_paths TEXT, acceptance_criteria TEXT, test_expectations TEXT)"
        )
        conn.execute(
            "INSERT INTO tasks VALUES (?, ?, ?, ?, ?, ?, ?)",
            ("parent", "Parent", "Keep the parser reliable", "worker", '["src"]', '["works"]', '["pytest"]'),
        )
        return conn.execute("SELECT * FROM tasks").fetchone()
    finally:
        conn.close()


def _team_task(task_id: str, status: str, sequence: int, *, blocker: str | None = None) -> dict:
    return {
        "id": task_id,
        "sequence": sequence,
        "title": f"Task {sequence}",
        "goal": "bounded work",
        "status": status,
        "owned_paths": ["src"],
        "acceptance_criteria": ["criterion"],
        "test_expectations": ["pytest"],
        "dependencies": [],
        "worker_subloop_id": None,
        "result_ref": None,
        "blocker": blocker,
        "metadata": {"large_history": "x" * 100_000, "parallel_group": "group-a"},
    }


def test_replan_prompt_excludes_superseded_history_and_compacts_review():
    tasks = [
        _team_task(f"old-{index}", "succeeded", index, blocker="superseded by team-lead replan")
        for index in range(80)
    ]
    tasks.extend(_team_task(f"pending-{index}", "pending", 80 + index) for index in range(6))
    tasks[80]["metadata"]["replan_retry_internal_task_ids"] = [f"old-{index}" for index in range(500)]

    prompt = replan_decomposition_prompt(
        _parent_task(),
        worker_team={"id": "team", "status": "failed", "team_lead_role": "team_lead", "metadata": {}},
        team_tasks=tasks,
        retry_internal_task_ids=[task["id"] for task in tasks],
        review={
            "policy_outcome": {"kind": "retryable_block"},
            "recommended_action": "retry_all",
            "reason": "narrow the work",
            "internal_tasks": [{"history": "x" * 100_000}],
        },
        max_internal_tasks=4,
    )

    payload = json.loads(prompt)
    assert len(prompt) < 20_000
    assert payload["accepted_internal_tasks"] == []
    assert [task["id"] for task in payload["stalled_internal_tasks"]] == [f"pending-{index}" for index in range(6)]
    assert "internal_tasks" not in payload["parent_review"]
    assert payload["retry_internal_task_ids"] == [f"pending-{index}" for index in range(6)]
    assert "replan_retry_internal_task_ids" not in payload["stalled_internal_tasks"][0]["metadata"]


def test_replan_can_use_read_only_verification_after_implementation_succeeded():
    parent = _parent_task()
    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Verify frontend behavior",
                        "goal": "Run the focused regression test and report the result.",
                        "owned_paths": ["src"],
                        "acceptance_criteria": ["test result is recorded"],
                        "estimated_reads": 2,
                        "estimated_writes": 0,
                        "task_kind": "verification",
                        "scope_kind": "analysis_slice",
                    }
                ]
            }
        ),
        parent_task=parent,
        max_internal_tasks=4,
        allow_discovery_only=True,
    )

    assert error is None
    assert specs is not None
    assert specs[0].metadata["estimated_writes"] == 0
