from __future__ import annotations

import json
import asyncio
from pathlib import Path

import pytest

from asec.model_clients.base import ModelRequest, ModelResponse
from asec.monitoring.artifacts import read_artifact
from asec.monitoring.storage.repositories.artifacts import get_artifact
from asec.planning.pm import VALIDATION_QUESTION_BY_FIELD
from asec.planning.requirements import get_requirements
from asec.review.product_validation import ProductAcceptanceSuiteOptions, run_product_acceptance_suite_async
from asec.review.quality_benchmarks import regression_coverage_command_text


def run_product_acceptance_suite(*args, **kwargs):
    return asyncio.run(run_product_acceptance_suite_async(*args, **kwargs))


class ProductSuiteWorkerClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        scenario_slug = _slug(payload["task"]["title"])
        path = f"pkg/{scenario_slug}.py"
        if len(self.requests) == 1:
            return ModelResponse(
                content=json.dumps(
                    {
                        "tool_execution_requests": [
                            {
                                "tool_name": "write_file",
                                "arguments": {
                                    "path": path,
                                    "content": f"SCENARIO = {scenario_slug!r}\n",
                                },
                                "working_directory": ".",
                            }
                        ],
                        "worker_result": {
                            "tests_run": [regression_coverage_command_text()],
                            "test_status": "passed",
                            "failures": [],
                            "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                            "notes": "requested product scenario edit",
                        },
                    }
                ),
                exit_code=0,
                model="fake-product-worker",
            )
        return ModelResponse(
            content=json.dumps(
                {
                    "tool_execution_requests": [],
                    "worker_result": {
                        "tests_run": [regression_coverage_command_text()],
                        "test_status": "passed",
                        "failures": [],
                        "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                        "notes": "product scenario complete",
                    },
                }
            ),
            exit_code=0,
            model="fake-product-worker",
        )


class ProductSuiteTeamLeadClient:
    async def complete(self, request: ModelRequest) -> ModelResponse:
        payload = json.loads(request.prompt)
        parent = payload["parent_task"]
        return ModelResponse(
            content=json.dumps(
                {
                    "internal_tasks": [
                        {
                            "title": parent["title"],
                            "goal": parent["goal"],
                            "owned_paths": parent["owned_paths"],
                            "acceptance_criteria": parent["acceptance_criteria"],
                            "test_expectations": parent["test_expectations"],
                            "assigned_role": parent["owner_role"],
                        }
                    ]
                }
            ),
            exit_code=0,
            model="fake-product-team-lead",
        )


def test_product_acceptance_suite_runs_workers_against_real_repo(conn, config):
    _copy_worker_prompt(config)
    target_repo = config.root / "target_repo"
    (target_repo / "pkg").mkdir(parents=True)
    (target_repo / "tests").mkdir()
    (target_repo / "pkg" / "__init__.py").write_text("", encoding="utf-8")

    result = run_product_acceptance_suite(
        conn,
        config,
        options=ProductAcceptanceSuiteOptions(
            repo_path=str(target_repo),
            owned_paths=["pkg", "tests"],
            isolate_worktrees=False,
            max_tool_rounds=2,
            architecture_client_factory=lambda: None,
            engineering_lead_client_factory=lambda: None,
            sprint_planner_client_factory=lambda: None,
        ),
        client_factory=ProductSuiteWorkerClient,
        team_lead_client_factory=ProductSuiteTeamLeadClient,
    )

    assert result.validation.satisfied is True
    assert all(item.observed_changed_files for item in result.validation.results)
    assert result.repository_evidence["small_feature_slice"] == [
        "pkg/implement_a_small_feature_slice.py"
    ]
    artifact = get_artifact(conn, result.artifact_ref)
    assert artifact is not None
    assert artifact["artifact_type"] == "product_validation_report"
    assert json.loads(read_artifact(config, artifact["content_ref"]))["validation"]["satisfied"] is True
    assert len(result.task_ids) == 5
    assert result.pending_allowlist_requests == []
    assert len(result.tick_results) == 12
    assert any(action.action_type == "pm_interview.ask_client_questions" for action in result.tick_results[0].actions)
    assert sorted(path.name for path in (target_repo / "pkg").glob("*.py")) == [
        "__init__.py",
        "add_regression_coverage.py",
        "fix_a_concrete_failing_test.py",
        "implement_a_small_feature_slice.py",
        "improve_bounded_error_handling.py",
        "refactor_one_large_module.py",
    ]
    assert all(item.satisfied for item in result.validation.results)

    second = run_product_acceptance_suite(
        conn,
        config,
        options=ProductAcceptanceSuiteOptions(
            repo_path=str(target_repo),
            project_id=result.project_id,
            owned_paths=["pkg", "tests"],
            isolate_worktrees=False,
            max_tool_rounds=2,
        ),
        client_factory=ProductSuiteWorkerClient,
        team_lead_client_factory=ProductSuiteTeamLeadClient,
    )
    assert second.task_ids == result.task_ids
    assert len(
        conn.execute("SELECT id FROM tasks WHERE project_id = ?", (result.project_id,)).fetchall()
    ) == 5


def test_product_acceptance_suite_rejects_invalid_launch_options(config):
    options = ProductAcceptanceSuiteOptions(
        repo_path=str(config.root / "missing-repo"),
        owned_paths=["pkg"],
    )

    with pytest.raises(ValueError, match="existing directory"):
        options.validate()

    repo = config.root / "repo"
    repo.mkdir()
    with pytest.raises(ValueError, match="relative"):
        ProductAcceptanceSuiteOptions(repo_path=str(repo), owned_paths=["../outside"]).validate()

    with pytest.raises(ValueError, match="pm_answers"):
        ProductAcceptanceSuiteOptions(repo_path=str(repo), owned_paths=["pkg"], pm_answers={"question": ""}).validate()


def test_product_acceptance_suite_can_complete_explicit_pm_input(conn, config):
    _copy_worker_prompt(config)
    target_repo = config.root / "pm_target_repo"
    (target_repo / "pkg").mkdir(parents=True)
    (target_repo / "tests").mkdir()
    answers = {
        question: f"Provided acceptance answer for {field}."
        for field, question in VALIDATION_QUESTION_BY_FIELD.items()
    }

    result = run_product_acceptance_suite(
        conn,
        config,
        options=ProductAcceptanceSuiteOptions(
            repo_path=str(target_repo),
            owned_paths=["pkg", "tests"],
            pm_answers=answers,
            approve_requirements=True,
            isolate_worktrees=False,
            max_tool_rounds=2,
        ),
        client_factory=ProductSuiteWorkerClient,
        team_lead_client_factory=ProductSuiteTeamLeadClient,
    )

    assert get_requirements(conn, result.project_id)["approval_status"] == "approved"
    assert len(result.tick_results) == 14
    assert result.validation.satisfied is True


def _copy_worker_prompt(config) -> None:
    source_prompt = Path(__file__).resolve().parents[2] / "prompts" / "general_software_engineer.md"
    (config.prompts_dir / "general_software_engineer.md").write_text(
        source_prompt.read_text(encoding="utf-8"),
        encoding="utf-8",
    )


def _slug(value: str) -> str:
    return "_".join(part for part in value.lower().replace("-", " ").split() if part)
