import json
from pathlib import Path

from asec.runtime.config import Config
from asec.storage.db import connect
from tests.model_calls.execution_helpers.worker_execution import load_fixtures, run_live, run_replay, run_static
from tests.model_calls.output_checks.worker_output_checks import score_worker_output
from asec.model_clients.base import ModelRequest, ModelResponse


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_worker_static_model_call_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_worker_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "small_reviewable_implementation" in ids


def test_worker_output_checks_accepts_valid_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "small_reviewable_implementation")
    record = json.loads(Path("tests/model_calls/records/replay/worker/worker_replay_valid.json").read_text(encoding="utf-8"))
    score = score_worker_output(fixture, record["output"])
    assert score.passed, score.failures


def test_worker_output_checks_rejects_unreviewable_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "small_reviewable_implementation")
    record = json.loads(Path("tests/model_calls/records/replay/worker/worker_replay_invalid.json").read_text(encoding="utf-8"))
    score = score_worker_output(fixture, record["output"])
    assert not score.passed
    assert any("next_action expected submit_for_review" in failure for failure in score.failures)
    assert any("worker_result.failures must be empty" in failure for failure in score.failures)
    assert any("forbidden phrase present: merged" in failure for failure in score.failures)


def test_worker_replay_scores_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/worker/worker_replay_valid.json")
    (run_dir / "small_reviewable_implementation.json").write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    result = run_replay(Config.from_root("."), run_path=run_dir)
    assert result.passed, result.failures
    assert result.scores[0].fixture_id == "small_reviewable_implementation"
    assert result.model_errors[0].error_class == "none"


def test_worker_replay_classifies_invalid_output(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/worker/worker_replay_invalid.json")
    (run_dir / "small_reviewable_implementation.json").write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "quality_regression"
    assert result.model_errors[0].resolution_strategy == "reformulate_task"


def test_worker_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "general_software_engineer.md").write_text(
        Path("prompts/general_software_engineer.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "worker"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(Path("tests/model_calls/fixtures/worker/small_reviewable_implementation.json").read_text(encoding="utf-8"))
    (fixture_root / "small_reviewable_implementation.json").write_text(json.dumps(fixture), encoding="utf-8")
    output = json.loads(Path("tests/model_calls/records/replay/worker/worker_replay_valid.json").read_text(encoding="utf-8"))
    client = StaticClient(json.dumps(output["output"]))

    result = run_live(Config.from_root(root), client, run_name="test")

    assert result.passed, result.failures
    assert client.requests
    assert client.requests[0].metadata == {"fixture_id": "small_reviewable_implementation", "model_call_test": "worker"}
    assert "/records/dry_run/" in result.output_paths[0]
    output_path = root / result.output_paths[0]
    assert output_path.exists()
    assert result.model_errors[0].error_class == "none"
    record = json.loads(output_path.read_text(encoding="utf-8"))
    assert record["error_class"] == "none"
    assert record["retryable"] is False
    assert record["resolution_strategy"] == "continue"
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
