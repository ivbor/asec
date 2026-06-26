from __future__ import annotations

import json
from dataclasses import asdict, dataclass
from pathlib import Path
from typing import Any

from asec.config import Config
from asec.model_clients.base import ModelClient, ModelRequest
from asec.prompt_eval import evaluate_pm_prompt_file
from asec.evals.pm_scoring import PMScore, score_pm_output


@dataclass(frozen=True)
class PMEvalResult:
    mode: str
    passed: bool
    scores: list[PMScore]
    output_paths: list[str]
    failures: list[str]


def fixture_dir(config: Config) -> Path:
    return config.root / "evals" / "pm" / "fixtures"


def runs_dir(config: Config) -> Path:
    path = config.root / "evals" / "pm" / "runs"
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


def run_static(config: Config, limit: int | None = None) -> PMEvalResult:
    failures: list[str] = []
    prompt_result = evaluate_pm_prompt_file(config.prompts_dir / "project_manager.md")
    if not prompt_result.passed:
        failures.extend(f"prompt:{item}" for item in prompt_result.missing)
    fixtures = load_fixtures(config, limit)
    for fixture in fixtures:
        failures.extend(_validate_fixture(fixture))
    return PMEvalResult("static", not failures, [], [], failures)


def run_replay(config: Config, run_path: str | Path | None = None, limit: int | None = None) -> PMEvalResult:
    fixtures = {fixture["id"]: fixture for fixture in load_fixtures(config, limit)}
    outputs = _load_outputs(config, run_path)
    scores: list[PMScore] = []
    failures: list[str] = []
    for output_record in outputs:
        fixture_id = output_record.get("fixture_id")
        fixture = fixtures.get(fixture_id)
        if fixture is None:
            failures.append(f"missing fixture for output: {fixture_id}")
            continue
        scores.append(score_pm_output(fixture, output_record.get("output", "")))
    if not outputs:
        failures.append("no replay outputs found")
    failures.extend(_score_failures(scores))
    return PMEvalResult("replay", not failures, scores, [], failures)


def run_live(
    config: Config,
    client: ModelClient,
    *,
    limit: int | None = None,
    run_name: str = "latest",
) -> PMEvalResult:
    static = run_static(config, limit)
    if not static.passed:
        return PMEvalResult("live", False, [], [], static.failures)

    prompt = (config.prompts_dir / "project_manager.md").read_text(encoding="utf-8")
    output_dir = runs_dir(config) / run_name
    output_dir.mkdir(parents=True, exist_ok=True)
    output_paths: list[str] = []
    scores: list[PMScore] = []
    for fixture in load_fixtures(config, limit):
        response = client.complete(
            ModelRequest(
                system_prompt=prompt,
                prompt=_fixture_prompt(fixture),
                working_directory=str(config.root),
                metadata={"fixture_id": fixture["id"], "eval": "pm"},
            )
        )
        record = {
            "fixture_id": fixture["id"],
            "exit_code": response.exit_code,
            "stderr": response.stderr,
            "model": response.model,
            "token_usage": response.token_usage,
            "output": response.content,
        }
        path = output_dir / f"{fixture['id']}.json"
        path.write_text(json.dumps(record, indent=2, sort_keys=True), encoding="utf-8")
        output_paths.append(str(path.relative_to(config.root)))
        scores.append(score_pm_output(fixture, response.content))
    failures = _score_failures(scores)
    return PMEvalResult("live", not failures, scores, output_paths, failures)


def result_to_dict(result: PMEvalResult) -> dict[str, Any]:
    return {
        "mode": result.mode,
        "passed": result.passed,
        "scores": [asdict(score) for score in result.scores],
        "output_paths": result.output_paths,
        "failures": result.failures,
    }


def _validate_fixture(fixture: dict[str, Any]) -> list[str]:
    failures = []
    for key in ["id", "description", "messages", "expected"]:
        if key not in fixture:
            failures.append(f"{fixture.get('id', 'unknown')}: missing {key}")
    if not isinstance(fixture.get("messages", []), list) or not fixture.get("messages"):
        failures.append(f"{fixture.get('id', 'unknown')}: messages must be non-empty list")
    if not isinstance(fixture.get("expected", {}), dict):
        failures.append(f"{fixture.get('id', 'unknown')}: expected must be object")
    return failures


def _fixture_prompt(fixture: dict[str, Any]) -> str:
    return json.dumps(
        {
            "scenario": fixture["description"],
            "messages": fixture["messages"],
            "expected_output": "Return only JSON following the PM Output Contract.",
        },
        indent=2,
        sort_keys=True,
    )


def _load_outputs(config: Config, run_path: str | Path | None) -> list[dict[str, Any]]:
    base = Path(run_path) if run_path is not None else runs_dir(config) / "latest"
    if not base.is_absolute():
        base = config.root / base
    if base.is_file():
        return [json.loads(base.read_text(encoding="utf-8"))]
    if not base.exists():
        return []
    return [json.loads(path.read_text(encoding="utf-8")) for path in sorted(base.glob("*.json"))]


def _score_failures(scores: list[PMScore]) -> list[str]:
    failures = []
    for score in scores:
        failures.extend(f"{score.fixture_id}: {failure}" for failure in score.failures)
    return failures

