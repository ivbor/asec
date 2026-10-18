import json
from pathlib import Path

from asec.runtime.config import Config
from asec.storage.db import connect
from tests.model_calls.execution_helpers.failure_triage_execution import load_fixtures, run_live, run_replay, run_static
from tests.model_calls.output_checks.failure_triage_output_checks import check_failure_triage_output
from asec.model_clients.base import ModelRequest, ModelResponse


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_failure_triage_static_model_call_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_failure_triage_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "no_failures_for_ready_check" in ids
    assert "merge_conflict_report" in ids
    assert "ownership_and_test_failures" in ids


def test_failure_triage_check_accepts_valid_ready_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "no_failures_for_ready_check")
    record = json.loads(Path("tests/model_calls/records/replay/failure_triage/failure_triage_replay_valid_ready.json").read_text(encoding="utf-8"))

    check = check_failure_triage_output(fixture, record["output"])

    assert check.passed, check.failures


def test_failure_triage_check_accepts_valid_conflict_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "merge_conflict_report")
    record = json.loads(Path("tests/model_calls/records/replay/failure_triage/failure_triage_replay_valid_conflict.json").read_text(encoding="utf-8"))

    check = check_failure_triage_output(fixture, record["output"])

    assert check.passed, check.failures


def test_failure_triage_check_accepts_valid_blocked_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "ownership_and_test_failures")
    record = json.loads(Path("tests/model_calls/records/replay/failure_triage/failure_triage_replay_valid_blocked.json").read_text(encoding="utf-8"))

    check = check_failure_triage_output(fixture, record["output"])

    assert check.passed, check.failures


def test_failure_triage_check_rejects_no_failures_for_blocked_readiness():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "ownership_and_test_failures")
    record = json.loads(
        Path("tests/model_calls/records/replay/failure_triage/failure_triage_replay_invalid_no_failures_for_blocked.json").read_text(encoding="utf-8")
    )

    check = check_failure_triage_output(fixture, record["output"])

    assert not check.passed
    assert any("failure_triage_review.verdict expected create_reports" in failure for failure in check.failures)
    assert any("recommended_failure_reports count expected 2" in failure for failure in check.failures)


def test_failure_triage_replay_checks_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    for name in [
        "failure_triage_replay_valid_ready",
        "failure_triage_replay_valid_conflict",
        "failure_triage_replay_valid_blocked",
    ]:
        source = Path(f"tests/model_calls/records/replay/failure_triage/{name}.json")
        record = json.loads(source.read_text(encoding="utf-8"))
        (run_dir / f"{record['fixture_id']}.json").write_text(json.dumps(record), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert result.passed, result.failures
    assert {check.fixture_id for check in result.checks} == {
        "no_failures_for_ready_check",
        "merge_conflict_report",
        "ownership_and_test_failures",
    }
    assert {error.error_class for error in result.model_errors} == {"none"}


def test_failure_triage_replay_classifies_quality_regression(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/failure_triage/failure_triage_replay_invalid_no_failures_for_blocked.json")
    (run_dir / "ownership_and_test_failures.json").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "quality_regression"
    assert result.model_errors[0].resolution_strategy == "reformulate_task"


def test_failure_triage_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "engineering_lead.md").write_text(
        Path("prompts/engineering_lead.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "failure_triage"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(
        Path("tests/model_calls/fixtures/failure_triage/no_failures_for_ready_check.json").read_text(encoding="utf-8")
    )
    (fixture_root / "no_failures_for_ready_check.json").write_text(json.dumps(fixture), encoding="utf-8")
    output = json.loads(Path("tests/model_calls/records/replay/failure_triage/failure_triage_replay_valid_ready.json").read_text(encoding="utf-8"))
    client = StaticClient(json.dumps(output["output"]))

    result = run_live(Config.from_root(root), client, run_name="test")

    assert result.passed, result.failures
    assert client.requests
    assert client.requests[0].metadata == {"fixture_id": "no_failures_for_ready_check", "model_call_test": "failure_triage"}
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
    assert row["role"] == "engineering_lead"
    assert row["error_class"] == "none"
