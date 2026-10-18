import json
from pathlib import Path

from asec.runtime.config import Config
from asec.storage.db import connect
from tests.model_calls.execution_helpers.worker_result_summary_execution import load_fixtures, run_live, run_replay, run_static
from tests.model_calls.output_checks.worker_result_summary_output_checks import check_worker_result_summary_output
from asec.model_clients.base import ModelRequest, ModelResponse
from tests.prompt_contracts.checks import (
    evaluate_worker_result_summary_prompt_file,
    validate_worker_result_summary_output,
)


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_worker_result_summary_prompt_static_contract_passes():
    result = evaluate_worker_result_summary_prompt_file(Path("prompts/general_software_engineer.md"))

    assert result.passed, result.missing


def test_worker_result_summary_static_model_call_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_worker_result_summary_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "passing_worker_result_summary" in ids


def test_worker_result_summary_validator_accepts_valid_payload():
    record = json.loads(Path("tests/model_calls/records/replay/worker_result_summary/worker_result_summary_replay_valid.json").read_text(encoding="utf-8"))

    result = validate_worker_result_summary_output(record["output"])

    assert result.passed, result.missing


def test_worker_result_summary_output_checks_accepts_valid_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "passing_worker_result_summary")
    record = json.loads(Path("tests/model_calls/records/replay/worker_result_summary/worker_result_summary_replay_valid.json").read_text(encoding="utf-8"))

    check = check_worker_result_summary_output(fixture, record["output"])

    assert check.passed, check.failures


def test_worker_result_summary_output_checks_rejects_invented_acceptance():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "passing_worker_result_summary")
    record = json.loads(
        Path("tests/model_calls/records/replay/worker_result_summary/worker_result_summary_replay_invalid_accepted.json").read_text(encoding="utf-8")
    )

    check = check_worker_result_summary_output(fixture, record["output"])

    assert not check.passed
    assert any("result_summary.changed_files missing required values" in failure for failure in check.failures)
    assert any("forbidden phrase present: accepted" in failure for failure in check.failures)


def test_worker_result_summary_replay_checks_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/worker_result_summary/worker_result_summary_replay_valid.json")
    (run_dir / "passing_worker_result_summary.json").write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert result.passed, result.failures
    assert result.checks[0].fixture_id == "passing_worker_result_summary"
    assert result.model_errors[0].error_class == "none"


def test_worker_result_summary_replay_classifies_invalid_output(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/worker_result_summary/worker_result_summary_replay_invalid_accepted.json")
    (run_dir / "passing_worker_result_summary.json").write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "quality_regression"
    assert result.model_errors[0].resolution_strategy == "reformulate_task"


def test_worker_result_summary_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "general_software_engineer.md").write_text(
        Path("prompts/general_software_engineer.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "worker_result_summary"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(
        Path("tests/model_calls/fixtures/worker_result_summary/passing_worker_result_summary.json").read_text(encoding="utf-8")
    )
    (fixture_root / "passing_worker_result_summary.json").write_text(json.dumps(fixture), encoding="utf-8")
    output = json.loads(Path("tests/model_calls/records/replay/worker_result_summary/worker_result_summary_replay_valid.json").read_text(encoding="utf-8"))
    client = StaticClient(json.dumps(output["output"]))

    result = run_live(Config.from_root(root), client, run_name="test")

    assert result.passed, result.failures
    assert client.requests
    assert client.requests[0].metadata == {
        "fixture_id": "passing_worker_result_summary",
        "model_call_test": "worker_result_summary",
    }
    assert "/records/dry_run/" in result.output_paths[0]
    output_path = root / result.output_paths[0]
    assert output_path.exists()
    assert result.model_errors[0].error_class == "none"
    record = json.loads(output_path.read_text(encoding="utf-8"))
    assert record["error_class"] == "none"
    assert record["model_invocation_id"] == result.model_invocation_ids[0]
    connection = connect(Config.from_root(root))
    try:
        row = connection.execute(
            "SELECT * FROM model_invocation_results WHERE id = ?",
            (record["model_invocation_id"],),
        ).fetchone()
    finally:
        connection.close()
    assert row["role"] == "general_software_engineer"
    assert row["error_class"] == "none"
