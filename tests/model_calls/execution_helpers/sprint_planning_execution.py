from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from asec.runtime.config import Config
from asec.storage.db import connect, init_db, transaction
from asec.model_clients.invocation_events import record_model_call_invocation
from tests.model_calls.output_checks.sprint_planning_output_checks import SprintPlanningScore, score_sprint_planning_output
from asec.model_clients.base import ModelClient, ModelRequest, ModelResponse
from asec.model_clients.errors import ModelErrorClassification, classify_model_response
from tests.prompt_contracts.checks import evaluate_sprint_planner_prompt_file
from tests.model_calls.paths import default_run_record_kind, fixture_dir as model_call_fixture_dir, record_dir, run_record_dir
from tests.model_calls.record_storage import write_model_call_record
from tests.model_calls.execution_helpers.model_client import complete_client


@dataclass(frozen=True)
class SprintPlanningModelCallTestResult:
    mode: str
    passed: bool
    scores: list[SprintPlanningScore]
    model_errors: list[ModelErrorClassification]
    output_paths: list[str]
    model_invocation_ids: list[str]
    failures: list[str]


def fixture_dir(config: Config) -> Path:
    return model_call_fixture_dir(config, "sprint_planning")


def runs_dir(config: Config, record_kind: str = "live") -> Path:
    path = record_dir(config, record_kind, "sprint_planning")
    path.mkdir(parents=True, exist_ok=True)
    return path


def load_fixtures(config: Config, limit: int | None = None) -> list[dict[str, Any]]:
    paths = sorted(fixture_dir(config).glob("*.json"))
    if limit is not None:
        paths = paths[:limit]
    fixtures = []
    for path in paths:
        data = json.loads(path.read_text(encoding="utf-8"))
        data["_path"] = str(path)
        fixtures.append(data)
    return fixtures


def run_static(config: Config, limit: int | None = None) -> SprintPlanningModelCallTestResult:
    failures: list[str] = []
    prompt = evaluate_sprint_planner_prompt_file(config.prompts_dir / "sprint_planner.md")
    if not prompt.passed:
        failures.extend(f"prompt:{item}" for item in prompt.missing)
    for fixture in load_fixtures(config, limit):
        failures.extend(_validate_fixture(fixture))
    return SprintPlanningModelCallTestResult("static", not failures, [], [], [], [], failures)


def run_replay(
    config: Config,
    run_path: str | Path | None = None,
    limit: int | None = None,
) -> SprintPlanningModelCallTestResult:
    fixtures = {fixture["id"]: fixture for fixture in load_fixtures(config, limit)}
    outputs = _load_outputs(config, run_path)
    scores: list[SprintPlanningScore] = []
    model_errors: list[ModelErrorClassification] = []
    failures: list[str] = []
    for output_record in outputs:
        fixture_id = output_record.get("fixture_id")
        fixture = fixtures.get(fixture_id)
        if fixture is None:
            failures.append(f"missing fixture for output: {fixture_id}")
            continue
        response = _response_from_record(output_record)
        score = score_sprint_planning_output(fixture, response.content)
        scores.append(score)
        model_errors.append(classify_model_response(response, score=score))
    if not outputs:
        failures.append("no replay outputs found")
    failures.extend(_score_failures(scores))
    return SprintPlanningModelCallTestResult("replay", not failures, scores, model_errors, [], [], failures)


def run_live(
    config: Config,
    client: ModelClient,
    *,
    limit: int | None = None,
    run_name: str = "latest",
    record_kind: str | None = None,
) -> SprintPlanningModelCallTestResult:
    static = run_static(config, limit)
    if not static.passed:
        return SprintPlanningModelCallTestResult("live", False, [], [], [], [], static.failures)

    init_db(config)
    conn = connect(config)
    output_dir = run_record_dir(config, record_kind or default_run_record_kind(client), "sprint_planning", run_name)
    output_paths: list[str] = []
    model_invocation_ids: list[str] = []
    scores: list[SprintPlanningScore] = []
    model_errors: list[ModelErrorClassification] = []
    system_prompt = (config.prompts_dir / "sprint_planner.md").read_text(encoding="utf-8")
    try:
        with transaction(conn):
            for fixture in load_fixtures(config, limit):
                fixture_prompt = _fixture_prompt(fixture)
                response = complete_client(
                    client,
                    ModelRequest(
                        system_prompt=system_prompt,
                        prompt=fixture_prompt,
                        working_directory=str(config.root),
                        metadata={"fixture_id": fixture["id"], "model_call_test": "sprint_planning"},
                    )
                )
                score = score_sprint_planning_output(fixture, response.content)
                model_error = classify_model_response(response, score=score)
                invocation_id = record_model_call_invocation(
                    conn,
                    config,
                    test_name="sprint_planning",
                    role="sprint_planner",
                    run_name=run_name,
                    fixture=fixture,
                    system_prompt=system_prompt,
                    fixture_prompt=fixture_prompt,
                    response=response,
                    model_error=model_error,
                )
                record = {
                    "fixture_id": fixture["id"],
                    "model_invocation_id": invocation_id,
                    "exit_code": response.exit_code,
                    "stderr": response.stderr,
                    "model": response.model,
                    "error_class": model_error.error_class,
                    "retryable": model_error.retryable,
                    "resolution_strategy": model_error.resolution_strategy,
                    "error_reason": model_error.reason,
                    "token_usage": response.token_usage,
                    "output": response.content,
                }
                path = output_dir / f"{fixture['id']}.json"
                write_model_call_record(config, path, record)
                output_paths.append(str(path.relative_to(config.root)))
                model_invocation_ids.append(invocation_id)
                scores.append(score)
                model_errors.append(model_error)
    finally:
        conn.close()
    failures = _score_failures(scores)
    return SprintPlanningModelCallTestResult(
        "live",
        not failures,
        scores,
        model_errors,
        output_paths,
        model_invocation_ids,
        failures,
    )


def result_to_dict(result: SprintPlanningModelCallTestResult) -> dict[str, Any]:
    return {
        "mode": result.mode,
        "passed": result.passed,
        "scores": [asdict(score) for score in result.scores],
        "model_errors": [asdict(model_error) for model_error in result.model_errors],
        "output_paths": result.output_paths,
        "model_invocation_ids": result.model_invocation_ids,
        "failures": result.failures,
    }


def _validate_fixture(fixture: dict[str, Any]) -> list[str]:
    failures = []
    for key in ["id", "description", "inputs", "expected"]:
        if key not in fixture:
            failures.append(f"{fixture.get('id', 'unknown')}: missing {key}")
    if not isinstance(fixture.get("inputs", {}), dict):
        failures.append(f"{fixture.get('id', 'unknown')}: inputs must be object")
    if not isinstance(fixture.get("expected", {}), dict):
        failures.append(f"{fixture.get('id', 'unknown')}: expected must be object")
    return failures


def _fixture_prompt(fixture: dict[str, Any]) -> str:
    return json.dumps(
        {
            "scenario": fixture["description"],
            "inputs": fixture["inputs"],
            "expected_output": "Return only JSON following the sprint planner Output Contract.",
        },
        indent=2,
        sort_keys=True,
    )


def _load_outputs(config: Config, run_path: str | Path | None) -> list[dict[str, Any]]:
    base = Path(run_path) if run_path is not None else record_dir(config, "replay", "sprint_planning")
    if not base.is_absolute():
        base = config.root / base
    if base.is_file():
        return [json.loads(base.read_text(encoding="utf-8"))]
    if not base.exists():
        return []
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(base.glob("*.json"))]


def _response_from_record(record: dict[str, Any]) -> ModelResponse:
    return ModelResponse(
        content=_record_output_content(record.get("output", "")),
        exit_code=int(record.get("exit_code", 0) or 0),
        stderr=str(record.get("stderr", "") or ""),
        model=record.get("model"),
        token_usage=record.get("token_usage"),
    )


def _record_output_content(output: Any) -> str:
    if isinstance(output, str):
        return output
    return json.dumps(output, sort_keys=True)


def _score_failures(scores: list[SprintPlanningScore]) -> list[str]:
    failures = []
    for score in scores:
        failures.extend(f"{score.fixture_id}: {failure}" for failure in score.failures)
    return failures
