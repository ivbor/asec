import json

from asec.planning.team_plan_modeling import parse_team_plan


class ParentTask(dict):
    def __getitem__(self, key):
        return super().__getitem__(key)


def test_parse_team_plan_allows_repo_root_parent_scope():
    parent = ParentTask(
        id="task-1",
        title="Parent",
        goal="Do repo-wide work.",
        owner_role="engineer",
        owned_paths=json.dumps(["."]),
        acceptance_criteria=json.dumps(["done"]),
        test_expectations=json.dumps(["pytest"]),
    )
    content = json.dumps(
        {
            "rationale": "split by area",
            "team_packages": [
                {
                    "title": "Docs and scripts",
                    "goal": "Update pilot evidence.",
                    "owned_paths": ["docs", "scripts/team-d"],
                    "acceptance_criteria": ["pilot evidence is updated"],
                    "estimated_worker_slices": 1,
                }
            ],
        }
    )

    specs, _, validation_error = parse_team_plan(content, parent_task=parent, max_parallel_teams=1)

    assert validation_error is None
    assert specs is not None
    assert specs[0].owned_paths == ["docs", "scripts/team-d"]


def test_parse_team_plan_rejects_paths_outside_repo_root_scope():
    parent = ParentTask(
        id="task-1",
        title="Parent",
        goal="Do repo-wide work.",
        owner_role="engineer",
        owned_paths=json.dumps(["."]),
        acceptance_criteria=json.dumps(["done"]),
        test_expectations=json.dumps(["pytest"]),
    )
    content = json.dumps(
        {
            "team_packages": [
                {
                    "title": "Unsafe",
                    "goal": "Escape repo.",
                    "owned_paths": ["../outside"],
                    "acceptance_criteria": ["done"],
                    "estimated_worker_slices": 1,
                }
            ],
        }
    )

    specs, _, validation_error = parse_team_plan(content, parent_task=parent, max_parallel_teams=1)

    assert specs is None
    assert validation_error == "team_packages[0].owned_paths must stay inside parent owned_paths"


def test_parse_team_plan_accepts_parent_acceptance_owned_ids():
    parent = ParentTask(
        id="task-1",
        title="Parent",
        goal="Do package work.",
        owner_role="engineer",
        owned_paths=json.dumps(["pkg"]),
        acceptance_criteria=json.dumps(["first behavior works"]),
        test_expectations=json.dumps(["pytest"]),
    )
    content = json.dumps(
        {
            "team_packages": [
                {
                    "title": "First package",
                    "goal": "Implement first behavior.",
                    "owned_paths": ["pkg/first"],
                    "acceptance_criteria": ["first behavior works"],
                    "parent_acceptance_owned_ids": ["AC1"],
                    "estimated_worker_slices": 1,
                }
            ],
        }
    )

    specs, _, validation_error = parse_team_plan(content, parent_task=parent, max_parallel_teams=1)

    assert validation_error is None
    assert specs is not None
    assert specs[0].metadata["parent_acceptance_owned"] == ["first behavior works"]
    assert specs[0].metadata["parent_acceptance_owned_ids"] == ["AC1"]


def test_parse_team_plan_rejects_unassigned_declared_parent_acceptance():
    parent = ParentTask(
        id="task-1",
        title="Parent",
        goal="Do package work.",
        owner_role="engineer",
        owned_paths=json.dumps(["pkg"]),
        acceptance_criteria=json.dumps(["first behavior works", "second behavior works"]),
        test_expectations=json.dumps(["pytest"]),
    )
    content = json.dumps(
        {
            "team_packages": [
                {
                    "title": "First package",
                    "goal": "Implement first behavior.",
                    "owned_paths": ["pkg/first"],
                    "parent_acceptance_owned_ids": ["AC1"],
                    "estimated_worker_slices": 1,
                }
            ]
        }
    )

    specs, _, validation_error = parse_team_plan(content, parent_task=parent, max_parallel_teams=1)

    assert specs is None
    assert validation_error is not None
    assert "leaves parent acceptance criteria unassigned" in validation_error


def test_parse_team_plan_normalizes_parent_acceptance_owned_aliases():
    parent = ParentTask(
        id="task-1",
        title="Parent",
        goal="Do package work.",
        owner_role="engineer",
        owned_paths=json.dumps(["pkg"]),
        acceptance_criteria=json.dumps(["first behavior works"]),
        test_expectations=json.dumps(["pytest"]),
    )
    content = json.dumps(
        {
            "team_packages": [
                {
                    "title": "First package",
                    "goal": "Implement first behavior.",
                    "owned_paths": ["pkg/first"],
                    "acceptance_criteria": ["first behavior works"],
                    "parent_acceptance_owned": ["ac1"],
                    "estimated_worker_slices": 1,
                }
            ],
        }
    )

    specs, _, validation_error = parse_team_plan(content, parent_task=parent, max_parallel_teams=1)

    assert validation_error is None
    assert specs is not None
    assert specs[0].metadata["parent_acceptance_owned"] == ["first behavior works"]
    assert specs[0].metadata["parent_acceptance_owned_ids"] == ["AC1"]


def test_parse_team_plan_reports_requires_further_parent_split():
    parent = ParentTask(
        id="task-1",
        title="Parent",
        goal="Do package work.",
        owner_role="engineer",
        owned_paths=json.dumps(["pkg"]),
        acceptance_criteria=json.dumps(["first behavior works"]),
        test_expectations=json.dumps(["pytest"]),
    )
    content = json.dumps(
        {
            "status": "requires_further_parent_split",
            "reason": "too many independent packages for one parent task",
        }
    )

    specs, _, validation_error = parse_team_plan(content, parent_task=parent, max_parallel_teams=1)

    assert specs is None
    assert validation_error == "requires_further_parent_split: too many independent packages for one parent task"


def test_parse_team_plan_unwraps_oversized_response_for_parent_split():
    parent = ParentTask(
        id="task-1",
        title="Parent",
        goal="Do package work.",
        owner_role="engineer",
        owned_paths=json.dumps(["src"]),
        acceptance_criteria=json.dumps(["first behavior works"]),
        test_expectations=json.dumps(["pytest"]),
    )
    content = json.dumps(
        {
            "oversized_response": {
                "status": "requires_further_parent_split",
                "reason": "two bounded parent tasks are required",
                "suggested_parent_tasks": [
                    {
                        "title": "First parent slice",
                        "goal": "Implement the first bounded slice.",
                    }
                ],
            }
        }
    )

    specs, _, validation_error = parse_team_plan(content, parent_task=parent, max_parallel_teams=1)

    assert specs is None
    assert validation_error == "requires_further_parent_split: two bounded parent tasks are required"


def test_parse_team_plan_ignores_empty_oversized_response_placeholder():
    parent = ParentTask(
        id="task-1",
        title="Parent",
        goal="Do package work.",
        owner_role="engineer",
        owned_paths=json.dumps(["src"]),
        acceptance_criteria=json.dumps(["first behavior works"]),
        test_expectations=json.dumps(["pytest"]),
    )
    content = json.dumps(
        {
            "oversized_response": {"status": "", "reason": "", "suggested_parent_tasks": []},
            "team_packages": [
                {
                    "title": "Implement behavior",
                    "goal": "Implement the bounded behavior.",
                    "owned_paths": ["src"],
                    "parent_acceptance_owned": ["first behavior works"],
                }
            ],
        }
    )

    specs, _, validation_error = parse_team_plan(content, parent_task=parent, max_parallel_teams=1)

    assert validation_error is None
    assert specs is not None
    assert [spec.title for spec in specs] == ["Implement behavior"]


def test_parse_team_plan_ignores_contradictory_empty_parent_split_envelope():
    parent = ParentTask(
        id="task-1",
        title="Parent",
        goal="Do package work.",
        owner_role="engineer",
        owned_paths=json.dumps(["src"]),
        acceptance_criteria=json.dumps(["first behavior works"]),
        test_expectations=json.dumps(["pytest"]),
    )
    content = json.dumps(
        {
            "oversized_response": {
                "status": "requires_further_parent_split",
                "reason": "the task fits the team limit",
                "suggested_parent_tasks": [],
            },
            "team_packages": [
                {
                    "title": "Implement behavior",
                    "goal": "Implement the bounded behavior.",
                    "owned_paths": ["src"],
                    "parent_acceptance_owned": ["first behavior works"],
                }
            ],
        }
    )

    specs, _, validation_error = parse_team_plan(content, parent_task=parent, max_parallel_teams=1)

    assert validation_error is None
    assert specs is not None


def test_parse_team_plan_recovers_only_surplus_closing_braces_after_valid_json():
    parent = ParentTask(
        id="task-1",
        title="Parent",
        goal="Do package work.",
        owner_role="engineer",
        owned_paths=json.dumps(["src"]),
        acceptance_criteria=json.dumps(["first behavior works"]),
        test_expectations=json.dumps(["pytest"]),
    )
    payload = {
        "team_packages": [
            {
                "title": "Implement behavior",
                "goal": "Implement the bounded behavior.",
                "owned_paths": ["src"],
                "parent_acceptance_owned": ["first behavior works"],
            }
        ]
    }

    specs, _, validation_error = parse_team_plan(
        json.dumps(payload) + "}\n",
        parent_task=parent,
        max_parallel_teams=1,
    )

    assert validation_error is None
    assert specs is not None

    specs, _, validation_error = parse_team_plan(
        json.dumps(payload) + "\nuntrusted trailing text",
        parent_task=parent,
        max_parallel_teams=1,
    )

    assert specs is None
    assert validation_error == "invalid JSON: Extra data"
