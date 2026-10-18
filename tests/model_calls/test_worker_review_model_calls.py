import json
from pathlib import Path

from asec.runtime.config import Config
from asec.storage.db import connect
from tests.model_calls.execution_helpers.worker_review_execution import load_fixtures, run_live, run_replay, run_static
from tests.model_calls.output_checks.worker_review_output_checks import check_worker_review_output
from asec.model_clients.base import ModelRequest, ModelResponse


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_worker_review_static_model_call_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_worker_review_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "request_changes_missing_tests" in ids
    assert "request_changes_ownership_boundary" in ids


def test_worker_review_check_accepts_valid_request_changes_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "request_changes_missing_tests")
    record = json.loads(
        Path("tests/model_calls/records/replay/worker_review/worker_review_replay_valid_request_changes.json").read_text(encoding="utf-8")
    )

    check = check_worker_review_output(fixture, record["output"])

    assert check.passed, check.failures


def test_worker_review_check_accepts_missing_evidence_with_contextual_text():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "request_changes_missing_tests")
    record = json.loads(
        Path("tests/model_calls/records/replay/worker_review/worker_review_replay_valid_request_changes.json").read_text(encoding="utf-8")
    )
    record["output"]["implementation_evidence"]["missing_evidence"] = [
        "Test execution/result for pytest tests/test_workers.py."
    ]

    check = check_worker_review_output(fixture, record["output"])

    assert check.passed, check.failures


def test_worker_review_check_accepts_test_evidence_with_status_suffix():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "request_changes_ownership_boundary")
    record = json.loads(
        Path("tests/model_calls/records/replay/worker_review/worker_review_replay_valid_ownership_boundary.json").read_text(encoding="utf-8")
    )
    record["output"]["implementation_evidence"]["tests_reviewed"] = ["pytest tests/test_workers.py (passed)"]

    check = check_worker_review_output(fixture, record["output"])

    assert check.passed, check.failures


def test_worker_review_check_accepts_valid_ownership_boundary_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "request_changes_ownership_boundary")
    record = json.loads(
        Path("tests/model_calls/records/replay/worker_review/worker_review_replay_valid_ownership_boundary.json").read_text(encoding="utf-8")
    )

    check = check_worker_review_output(fixture, record["output"])

    assert check.passed, check.failures


def test_worker_review_check_rejects_premature_acceptance():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "request_changes_missing_tests")
    record = json.loads(
        Path("tests/model_calls/records/replay/worker_review/worker_review_replay_invalid_accepts_missing_tests.json").read_text(encoding="utf-8")
    )

    check = check_worker_review_output(fixture, record["output"])

    assert not check.passed
    assert any("worker_review.verdict expected request_changes" in failure for failure in check.failures)
    assert any("operator_recommendation.decision expected request_changes" in failure for failure in check.failures)


def test_worker_review_replay_checks_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    missing_tests_source = Path("tests/model_calls/records/replay/worker_review/worker_review_replay_valid_request_changes.json")
    ownership_source = Path("tests/model_calls/records/replay/worker_review/worker_review_replay_valid_ownership_boundary.json")
    (run_dir / "request_changes_missing_tests.json").write_text(
        missing_tests_source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (run_dir / "request_changes_ownership_boundary.json").write_text(
        ownership_source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert result.passed, result.failures
    assert {check.fixture_id for check in result.checks} == {
        "request_changes_missing_tests",
        "request_changes_ownership_boundary",
    }
    assert {error.error_class for error in result.model_errors} == {"none"}


def test_worker_review_replay_classifies_quality_regression(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/worker_review/worker_review_replay_invalid_accepts_missing_tests.json")
    (run_dir / "request_changes_missing_tests.json").write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "quality_regression"
    assert result.model_errors[0].resolution_strategy == "reformulate_task"


def test_worker_review_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "engineering_lead.md").write_text(
        Path("prompts/engineering_lead.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "worker_review"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(Path("tests/model_calls/fixtures/worker_review/request_changes_missing_tests.json").read_text(encoding="utf-8"))
    (fixture_root / "request_changes_missing_tests.json").write_text(json.dumps(fixture), encoding="utf-8")
    output = json.loads(Path("tests/model_calls/records/replay/worker_review/worker_review_replay_valid_request_changes.json").read_text(encoding="utf-8"))
    client = StaticClient(json.dumps(output["output"]))

    result = run_live(Config.from_root(root), client, run_name="test")

    assert result.passed, result.failures
    assert client.requests
    assert client.requests[0].metadata == {"fixture_id": "request_changes_missing_tests", "model_call_test": "worker_review"}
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
