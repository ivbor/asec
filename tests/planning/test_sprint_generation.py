import asyncio
import json
from pathlib import Path

from asec.control.capabilities import upsert_capability
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.planning.architecture_versions import create_architecture_package_revision
from asec.planning.models import ArchitecturePackageRevisionCreate, TeamBoundaryCreate
from asec.planning.sprint_generation import _parse_sprint_response, generate_sprint_plan_from_model
from asec.planning.sprint_tasks import list_sprint_task_candidates
from asec.planning.team_boundaries import create_team_boundary
from tests.planning.test_architecture import approve_project_requirements, make_project
from tests.planning.test_architecture_versions import make_approved_package_for_project


class SprintPlannerCapturingClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        prompt = json.loads(request.prompt)
        return ModelResponse(
            content=json.dumps(
                {
                    "sprint_plan": {
                        "project_id": prompt["project_id"],
                        "architecture_package_id": prompt["architecture_package"]["id"],
                        "architecture_revision_id": prompt["architecture_revision"]["id"],
                        "number": prompt["sprint_number"],
                        "goal": "Create a focused planning task from known capabilities.",
                        "capacity_budget": "one task",
                        "token_budget": 1000,
                    },
                    "task_candidates": [
                        {
                            "title": "Add planning capability context",
                            "goal": "Include known capabilities in sprint planner model input.",
                            "owner_role": "planning",
                            "team_boundary_id": prompt["team_boundaries"][0]["id"],
                            "owned_paths": ["asec/planning"],
                            "dependencies": [],
                            "required_capabilities": ["pytest"],
                            "acceptance_criteria": ["sprint planner input includes known capabilities"],
                            "test_expectations": ["pytest tests/planning/test_sprint_generation.py"],
                            "risk_notes": [],
                        }
                    ],
                    "capability_review": {
                        "required_capabilities": ["pytest"],
                        "known_gaps": [],
                        "waiver_recommendations": [],
                    },
                    "risks": [],
                    "next_action": "create_draft_sprint_plan",
                }
            ),
            exit_code=0,
            model="static",
        )


def test_sprint_generation_includes_known_capabilities_in_model_input(conn, config):
    config.prompts_dir.mkdir(parents=True, exist_ok=True)
    (config.prompts_dir / "sprint_planner.md").write_text(
        Path("prompts/sprint_planner.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = make_approved_package_for_project(conn, config, project_id)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    create_team_boundary(
        conn,
        config,
        TeamBoundaryCreate(
            architecture_package_id=package_id,
            name="Planning",
            responsibilities=["Planning services"],
            owned_paths=["asec/planning"],
            interfaces=["Graph nodes call planning services"],
        ),
    )
    upsert_capability(
        conn,
        name="pytest",
        kind="test_runner",
        status="available",
        project_id=project_id,
        config=config,
    )
    client = SprintPlannerCapturingClient()

    result = asyncio.run(generate_sprint_plan_from_model(conn, config, project_id=project_id, client=client))

    prompt = json.loads(client.requests[0].prompt)
    assert result.status == "done"
    assert prompt["architecture_revision"]["id"] == revision_id
    assert prompt["known_capabilities"] == [
        {
            "name": "pytest",
            "kind": "test_runner",
            "status": "available",
            "scope": None,
            "risk_level": "low",
            "approval_required": False,
        }
    ]
    candidates = list_sprint_task_candidates(conn, sprint_plan_id=result.sprint_plan_id)
    assert [candidate["title"] for candidate in candidates] == ["Add planning capability context"]


def test_sprint_generation_parser_accepts_parent_split_response():
    payload, validation = _parse_sprint_response(
        json.dumps(
            {
                "status": "requires_further_parent_split",
                "reason": "architecture revision spans unrelated APIs and UI workflows",
                "suggested_parent_tasks": [
                    {
                        "title": "API workflow",
                        "goal": "Implement the bounded API workflow.",
                        "owned_paths": ["asec/interfaces/api"],
                        "acceptance_criteria": ["API workflow handles approved requests"],
                        "test_expectations": ["pytest tests/interfaces/test_api_routes.py"],
                        "dependency_notes": [],
                    }
                ],
            }
        ),
        project_id="project-1",
        package_id="package-1",
        revision_id="revision-1",
    )

    assert validation.passed is False
    assert payload["blockers"] == [
        "requires_further_parent_split: architecture revision spans unrelated APIs and UI workflows"
    ]


def test_sprint_generation_parser_rejects_unresolved_candidate_dependencies():
    payload, validation = _parse_sprint_response(
        json.dumps(
            {
                "sprint_plan": {
                    "project_id": "project-1",
                    "architecture_package_id": "package-1",
                    "architecture_revision_id": "revision-1",
                    "number": 1,
                    "goal": "Create bounded task parents.",
                },
                "task_candidates": [
                    {
                        "title": "Implement API",
                        "goal": "Implement the API request lifecycle.",
                        "owner_role": "backend",
                        "owned_paths": ["asec/interfaces/api"],
                        "dependencies": ["Hidden discovery output"],
                        "required_capabilities": [],
                        "acceptance_criteria": ["API requests persist and return status"],
                        "test_expectations": ["pytest tests/interfaces/test_api_routes.py"],
                        "risk_notes": [],
                    }
                ],
                "capability_review": {
                    "required_capabilities": [],
                    "known_gaps": [],
                    "waiver_recommendations": [],
                },
                "risks": [],
                "next_action": "create_draft_sprint_plan",
            }
        ),
        project_id="project-1",
        package_id="package-1",
        revision_id="revision-1",
    )

    assert validation.passed is False
    assert any("dependency must reference" in failure for failure in validation.failures)
