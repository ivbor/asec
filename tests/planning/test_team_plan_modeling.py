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
