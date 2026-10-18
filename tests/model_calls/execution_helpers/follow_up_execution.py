from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from asec.runtime.config import Config
from asec.storage.db import connect, init_db, transaction
from asec.model_clients.invocation_events import record_model_call_invocation
from tests.model_calls.output_checks.follow_up_output_checks import FollowUpCheck, check_follow_up_output
from asec.model_clients.base import ModelClient, ModelRequest, ModelResponse
from asec.model_clients.errors import ModelErrorClassification, classify_model_response
from tests.prompt_contracts.checks import evaluate_engineering_lead_prompt_file
from tests.model_calls.execution_helpers.model_client import complete_client
from tests.model_calls.paths import default_run_record_kind, fixture_dir as model_call_fixture_dir, record_dir, run_record_dir
from tests.model_calls.record_storage import write_model_call_record


@dataclass(frozen=True)
class FollowUpModelCallTestResult:
    mode: str
    passed: bool
    checks: list[FollowUpCheck]
    model_errors: list[ModelErrorClassification]
    output_paths: list[str]
    model_invocation_ids: list[str]
    failures: list[str]


def fixture_dir(config: Config) -> Path:
    return model_call_fixture_dir(config, "follow_up")


def runs_dir(config: Config, record_kind: str = "live") -> Path:
    path = record_dir(config, record_kind, "follow_up")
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


def run_static(config: Config, limit: int | None = None) -> FollowUpModelCallTestResult:
    failures: list[str] = []
    prompt = evaluate_engineering_lead_prompt_file(config.prompts_dir / "engineering_lead.md")
    if not prompt.passed:
        failures.extend(f"prompt:{item}" for item in prompt.missing)
    for fixture in load_fixtures(config, limit):
        failures.extend(_validate_fixture(fixture))
    return FollowUpModelCallTestResult("static", not failures, [], [], [], [], failures)


def run_replay(
    config: Config,
    run_path: str | Path | None = None,
    limit: int | None = None,
) -> FollowUpModelCallTestResult:
    fixtures = {fixture["id"]: fixture for fixture in load_fixtures(config, limit)}
    outputs = _load_outputs(config, run_path)
    checks: list[FollowUpCheck] = []
    model_errors: list[ModelErrorClassification] = []
    failures: list[str] = []
    for output_record in outputs:
        fixture_id = output_record.get("fixture_id")
        fixture = _fixture_for_output(fixtures, str(fixture_id))
        if fixture is None:
            failures.append(f"missing fixture for output: {fixture_id}")
            continue
        response = _response_from_record(output_record)
        check = check_follow_up_output(fixture, response.content)
        checks.append(check)
        model_errors.append(classify_model_response(response, score=check))
    if not outputs:
        failures.append("no replay outputs found")
    failures.extend(_check_failures(checks))
    return FollowUpModelCallTestResult("replay", not failures, checks, model_errors, [], [], failures)


def run_live(
    config: Config,
    client: ModelClient,
    *,
    limit: int | None = None,
    run_name: str = "latest",
    record_kind: str | None = None,
) -> FollowUpModelCallTestResult:
    static = run_static(config, limit)
    if not static.passed:
        return FollowUpModelCallTestResult("live", False, [], [], [], [], static.failures)

    init_db(config)
    conn = connect(config)
    system_prompt = (config.prompts_dir / "engineering_lead.md").read_text(encoding="utf-8")
    output_dir = run_record_dir(config, record_kind or default_run_record_kind(client), "follow_up", run_name)
    output_paths: list[str] = []
    model_invocation_ids: list[str] = []
    checks: list[FollowUpCheck] = []
    model_errors: list[ModelErrorClassification] = []
    try:
        with transaction(conn):
            for fixture in load_fixtures(config, limit):
                if "steps" in fixture:
                    step_outputs = _run_live_steps(conn, config, client, system_prompt, fixture, output_dir)
                    output_paths.extend(step_outputs[0])
                    model_invocation_ids.extend(step_outputs[1])
                    checks.extend(step_outputs[2])
                    model_errors.extend(step_outputs[3])
                else:
                    fixture_prompt = _fixture_prompt(fixture)
                    response = complete_client(
                        client,
                        ModelRequest(
                            system_prompt=system_prompt,
                            prompt=fixture_prompt,
                            working_directory=str(config.root),
                            metadata={"fixture_id": fixture["id"], "model_call_test": "follow_up"},
                        )
                    )
                    check = check_follow_up_output(fixture, response.content)
                    model_error = classify_model_response(response, score=check)
                    invocation_id = record_model_call_invocation(
                        conn,
                        config,
                        test_name="follow_up",
                        role="engineering_lead",
                        run_name=run_name,
                        fixture=fixture,
                        system_prompt=system_prompt,
                        fixture_prompt=fixture_prompt,
                        response=response,
                        model_error=model_error,
                    )
                    record = _output_record(fixture["id"], invocation_id, response, model_error)
                    path = output_dir / f"{fixture['id']}.json"
                    write_model_call_record(config, path, record)
                    output_paths.append(str(path.relative_to(config.root)))
                    model_invocation_ids.append(invocation_id)
                    checks.append(check)
                    model_errors.append(model_error)
    finally:
        conn.close()
    failures = _check_failures(checks)
    return FollowUpModelCallTestResult(
        "live",
        not failures,
        checks,
        model_errors,
        output_paths,
        model_invocation_ids,
        failures,
    )


def result_to_dict(result: FollowUpModelCallTestResult) -> dict[str, Any]:
    return {
        "mode": result.mode,
        "passed": result.passed,
        "checks": [asdict(check) for check in result.checks],
        "model_errors": [asdict(model_error) for model_error in result.model_errors],
        "output_paths": result.output_paths,
        "model_invocation_ids": result.model_invocation_ids,
        "failures": result.failures,
    }


def _validate_fixture(fixture: dict[str, Any]) -> list[str]:
    failures = []
    required = ["id", "description", "steps"] if "steps" in fixture else ["id", "description", "inputs", "expected"]
    for key in required:
        if key not in fixture:
            failures.append(f"{fixture.get('id', 'unknown')}: missing {key}")
    if "steps" in fixture:
        if not isinstance(fixture.get("steps"), list) or not fixture["steps"]:
            failures.append(f"{fixture.get('id', 'unknown')}: steps must be non-empty list")
        for index, step in enumerate(fixture.get("steps", [])):
            if not isinstance(step, dict):
                failures.append(f"{fixture.get('id', 'unknown')}: steps[{index}] must be object")
                continue
            for key in ["id", "inputs", "expected"]:
                if key not in step:
                    failures.append(f"{fixture.get('id', 'unknown')}: steps[{index}] missing {key}")
            if not isinstance(step.get("inputs", {}), dict):
                failures.append(f"{fixture.get('id', 'unknown')}: steps[{index}].inputs must be object")
            if not isinstance(step.get("expected", {}), dict):
                failures.append(f"{fixture.get('id', 'unknown')}: steps[{index}].expected must be object")
    elif not isinstance(fixture.get("inputs", {}), dict):
        failures.append(f"{fixture.get('id', 'unknown')}: inputs must be object")
    if "steps" not in fixture and not isinstance(fixture.get("expected", {}), dict):
        failures.append(f"{fixture.get('id', 'unknown')}: expected must be object")
    return failures


def _fixture_prompt(fixture: dict[str, Any]) -> str:
    return json.dumps(
        {
            "scenario": fixture["description"],
            "inputs": fixture["inputs"],
            "expected_output": "Return only JSON following the engineering-lead follow-up proposal Output Contract.",
        },
        indent=2,
        sort_keys=True,
    )


def _step_prompt(fixture: dict[str, Any], step: dict[str, Any], prior_outputs: list[dict[str, Any]]) -> str:
    inputs = dict(step["inputs"])
    inputs.update(_conditional_inputs(step, prior_outputs))
    return json.dumps(
        {
            "scenario": fixture["description"],
            "step": step["id"],
            "inputs": inputs,
            "prior_outputs": prior_outputs,
            "expected_output": "Return only JSON following the engineering-lead follow-up proposal Output Contract.",
        },
        indent=2,
        sort_keys=True,
    )


def _conditional_inputs(step: dict[str, Any], prior_outputs: list[dict[str, Any]]) -> dict[str, Any]:
    if not prior_outputs:
        return {}
    last_output = prior_outputs[-1]
    ready = last_output.get("proposal_review", {}).get("ready_for_operator")
    merged: dict[str, Any] = {}
    for item in step.get("conditional_inputs", []):
        if item.get("if_prior_ready_for_operator") is ready:
            merged.update(item.get("inputs", {}))
    return merged


def _load_outputs(config: Config, run_path: str | Path | None) -> list[dict[str, Any]]:
    base = Path(run_path) if run_path is not None else record_dir(config, "replay", "follow_up")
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


def _run_live_steps(
    conn: Any,
    config: Config,
    client: ModelClient,
    system_prompt: str,
    fixture: dict[str, Any],
    output_dir: Path,
) -> tuple[list[str], list[str], list[FollowUpCheck], list[ModelErrorClassification]]:
    output_paths: list[str] = []
    model_invocation_ids: list[str] = []
    checks: list[FollowUpCheck] = []
    model_errors: list[ModelErrorClassification] = []
    prior_outputs: list[dict[str, Any]] = []
    for step in fixture["steps"]:
        step_fixture = _step_fixture(fixture, step)
        fixture_prompt = _step_prompt(fixture, step, prior_outputs)
        response = complete_client(
            client,
            ModelRequest(
                system_prompt=system_prompt,
                prompt=fixture_prompt,
                working_directory=str(config.root),
                metadata={"fixture_id": step_fixture["id"], "model_call_test": "follow_up", "step": step["id"]},
            )
        )
        check = check_follow_up_output(step_fixture, response.content)
        model_error = classify_model_response(response, score=check)
        invocation_id = record_model_call_invocation(
            conn,
            config,
            test_name="follow_up",
            role="engineering_lead",
            run_name=output_dir.name,
            fixture=step_fixture,
            system_prompt=system_prompt,
            fixture_prompt=fixture_prompt,
            response=response,
            model_error=model_error,
        )
        record = _output_record(step_fixture["id"], invocation_id, response, model_error)
        path = output_dir / f"{fixture['id']}__{step['id']}.json"
        write_model_call_record(config, path, record)
        output_paths.append(str(path.relative_to(config.root)))
        model_invocation_ids.append(invocation_id)
        checks.append(check)
        model_errors.append(model_error)
        prior_outputs.append(_parsed_output(response.content))
    return output_paths, model_invocation_ids, checks, model_errors


def _step_fixture(fixture: dict[str, Any], step: dict[str, Any]) -> dict[str, Any]:
    return {
        "id": f"{fixture['id']}::{step['id']}",
        "description": f"{fixture['description']} ({step['id']})",
        "inputs": step["inputs"],
        "expected": step["expected"],
    }


def _fixture_for_output(fixtures: dict[str, dict[str, Any]], fixture_id: str) -> dict[str, Any] | None:
    if fixture_id in fixtures:
        return fixtures[fixture_id]
    if "::" not in fixture_id:
        return None
    parent_id, step_id = fixture_id.split("::", 1)
    parent = fixtures.get(parent_id)
    if parent is None:
        return None
    for step in parent.get("steps", []):
        if step.get("id") == step_id:
            return _step_fixture(parent, step)
    return None


def _parsed_output(content: str) -> dict[str, Any]:
    try:
        data = json.loads(content)
    except json.JSONDecodeError:
        return {}
    return data if isinstance(data, dict) else {}


def _output_record(
    fixture_id: str,
    invocation_id: str,
    response: ModelResponse,
    model_error: ModelErrorClassification,
) -> dict[str, Any]:
    return {
        "fixture_id": fixture_id,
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


def _check_failures(checks: list[FollowUpCheck]) -> list[str]:
    failures = []
    for check in checks:
        failures.extend(f"{check.fixture_id}: {failure}" for failure in check.failures)
    return failures
