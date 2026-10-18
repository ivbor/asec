"""Regression coverage for parent-split transitions driven by main-tick execution.

These tests deliberately use the public main-tick entry point rather than
calling split helpers directly.  A recursive split must survive task promotion,
dispatch, and the model-envelope boundary on every generation.
"""

from __future__ import annotations

import json

from asec.control.tasks import get_task
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.monitoring.audit import list_events
from asec.planning.team_plan_modeling import parse_team_plan
from asec.worker.team_decomposition_parser import parse_model_decomposition
from tests.integration.test_main_tick import _planned_task, run_main_tick


class RecursiveSplitLead:
    """Returns one canonical and one wrapped split envelope across generations."""

    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        parent = json.loads(request.prompt)["parent_task"]
        if parent["title"] == "Root migration":
            payload = {
                "status": "requires_further_parent_split",
                "reason": "The API migration must be bounded before worker decomposition.",
                "suggested_parent_tasks": [_child_contract("API migration", "pkg/api")],
            }
        elif parent["title"] == "API migration":
            payload = {
                "oversized_response": {
                    "status": "requires_further_parent_split",
                    "reason": "Authentication needs its own bounded parent task.",
                    "suggested_parent_tasks": [_child_contract("Authentication migration", "pkg/api/auth")],
                }
            }
        else:  # This test must stop before any actual worker execution.
            raise AssertionError(f"unexpected decomposition parent: {parent['title']}")
        return ModelResponse(content=json.dumps(payload), exit_code=0, model="recursive-split-lead")


class NeverWorker:
    async def complete(self, _request: ModelRequest) -> ModelResponse:
        raise AssertionError("worker execution is not expected while every generation requests a parent split")


def _child_contract(title: str, path: str) -> dict[str, object]:
    return {
        "title": title,
        "goal": f"Implement the bounded {title.lower()} workflow.",
        "owned_paths": [path],
        "acceptance_criteria": [f"{title} behavior is implemented"],
        "test_expectations": ["pytest -q tests/integration"],
    }


def _named_planned_task(conn, config, title: str, *, acceptance_criteria: list[str] | None = None) -> tuple[str, str]:
    project_id, task_id = _planned_task(conn, config, acceptance_criteria=acceptance_criteria)
    conn.execute("UPDATE tasks SET title = ?, goal = ? WHERE id = ?", (title, f"Implement {title.lower()}.", task_id))
    conn.commit()
    return project_id, task_id


def test_main_tick_recursively_promotes_and_splits_parent_tasks(conn, config):
    project_id, root_id = _named_planned_task(
        conn,
        config,
        "Root migration",
        acceptance_criteria=["Root migration behavior is implemented"],
    )
    lead = RecursiveSplitLead()

    first = run_main_tick(
        conn,
        config,
        project_id=project_id,
        dispatch_workers=True,
        client_factory=NeverWorker,
        team_lead_client_factory=lambda: lead,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )
    assert first.dispatch_result is not None
    assert get_task(conn, root_id)["status"] == "blocked"
    child = conn.execute(
        "SELECT * FROM tasks WHERE dependencies LIKE ?", (f"%source_task:{root_id}%",)
    ).fetchone()
    assert child is not None
    assert child["status"] == "planned"

    second = run_main_tick(
        conn,
        config,
        project_id=project_id,
        dispatch_workers=True,
        client_factory=NeverWorker,
        team_lead_client_factory=lambda: lead,
        isolate_worktrees=False,
        enforce_tool_loop=False,
    )
    assert second.dispatch_result is not None
    assert get_task(conn, child["id"])["status"] == "blocked"
    grandchild = conn.execute(
        "SELECT * FROM tasks WHERE dependencies LIKE ?", (f"%source_task:{child['id']}%",)
    ).fetchone()
    assert grandchild is not None
    assert grandchild["status"] == "planned"
    assert json.loads(grandchild["dependencies"]) == [f"source_task:{root_id}", f"source_task:{child['id']}"]
    assert len(lead.requests) == 2
    assert [event["event_type"] for event in list_events(conn, limit=30)].count(
        "task.blocked_by_parent_split_required"
    ) == 2


def test_decomposition_parser_accepts_prompt_documented_wrapped_split_envelope(conn, config):
    _project_id, task_id = _named_planned_task(conn, config, "Wrapped split parent")
    parent = get_task(conn, task_id)
    specs, error = parse_model_decomposition(
        json.dumps({"oversized_response": {"status": "requires_further_parent_split", "reason": "too broad", "suggested_parent_tasks": []}}),
        parent_task=parent,
        max_internal_tasks=2,
    )
    assert specs is None
    assert error == "requires_further_parent_split: too broad"


def test_planner_rejects_split_and_package_envelope_contradiction(conn, config):
    _project_id, task_id = _named_planned_task(conn, config, "Contradictory planner parent")
    parent = get_task(conn, task_id)
    specs, _rationale, error = parse_team_plan(
        json.dumps(
            {
                "team_packages": [{"title": "Package", "goal": "Implement package", "owned_paths": ["pkg"]}],
                "oversized_response": {
                    "status": "requires_further_parent_split",
                    "reason": "too broad",
                    "suggested_parent_tasks": [_child_contract("Split package", "pkg/split")],
                },
            }
        ),
        parent_task=parent,
        max_parallel_teams=2,
    )
    assert specs is None
    assert error == "contradictory engineering team plan: parent split cannot be combined with team_packages"
