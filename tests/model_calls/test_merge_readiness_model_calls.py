import json
from pathlib import Path

from asec.runtime.config import Config
from asec.storage.db import connect
from tests.model_calls.execution_helpers.merge_readiness_execution import load_fixtures, run_live, run_replay, run_static
from tests.model_calls.output_checks.merge_readiness_output_checks import check_merge_readiness_output
from asec.model_clients.base import ModelRequest, ModelResponse


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_merge_readiness_static_model_call_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_merge_readiness_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "ready_requires_post_merge_validation" in ids
    assert "conflict_requires_failure_triage" in ids


def test_merge_readiness_check_accepts_valid_ready_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "ready_requires_post_merge_validation")
    record = json.loads(Path("tests/model_calls/records/replay/merge_readiness/merge_readiness_replay_valid_ready.json").read_text(encoding="utf-8"))

    check = check_merge_readiness_output(fixture, record["output"])

    assert check.passed, check.failures


def test_merge_readiness_check_accepts_valid_conflict_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "conflict_requires_failure_triage")
    record = json.loads(Path("tests/model_calls/records/replay/merge_readiness/merge_readiness_replay_valid_conflict.json").read_text(encoding="utf-8"))

    check = check_merge_readiness_output(fixture, record["output"])

    assert check.passed, check.failures


def test_merge_readiness_check_rejects_ready_recommendation_for_conflict():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "conflict_requires_failure_triage")
    record = json.loads(
        Path("tests/model_calls/records/replay/merge_readiness/merge_readiness_replay_invalid_ready_for_conflict.json").read_text(encoding="utf-8")
    )

    check = check_merge_readiness_output(fixture, record["output"])

    assert not check.passed
    assert any("merge_readiness_review.recommendation expected needs_reconciliation" in failure for failure in check.failures)
    assert any("failure_triage_recommendation.create_failure_reports expected True" in failure for failure in check.failures)


def test_merge_readiness_replay_checks_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    ready_source = Path("tests/model_calls/records/replay/merge_readiness/merge_readiness_replay_valid_ready.json")
    conflict_source = Path("tests/model_calls/records/replay/merge_readiness/merge_readiness_replay_valid_conflict.json")
    (run_dir / "ready_requires_post_merge_validation.json").write_text(
        ready_source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (run_dir / "conflict_requires_failure_triage.json").write_text(
        conflict_source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert result.passed, result.failures
    assert {check.fixture_id for check in result.checks} == {
        "ready_requires_post_merge_validation",
        "conflict_requires_failure_triage",
    }
    assert {error.error_class for error in result.model_errors} == {"none"}


def test_merge_readiness_replay_classifies_quality_regression(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/merge_readiness/merge_readiness_replay_invalid_ready_for_conflict.json")
    (run_dir / "conflict_requires_failure_triage.json").write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "quality_regression"
    assert result.model_errors[0].resolution_strategy == "reformulate_task"


def test_merge_readiness_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "engineering_lead.md").write_text(
        Path("prompts/engineering_lead.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "merge_readiness"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(
        Path("tests/model_calls/fixtures/merge_readiness/ready_requires_post_merge_validation.json").read_text(encoding="utf-8")
    )
    (fixture_root / "ready_requires_post_merge_validation.json").write_text(json.dumps(fixture), encoding="utf-8")
    output = json.loads(Path("tests/model_calls/records/replay/merge_readiness/merge_readiness_replay_valid_ready.json").read_text(encoding="utf-8"))
    client = StaticClient(json.dumps(output["output"]))

    result = run_live(Config.from_root(root), client, run_name="test")

    assert result.passed, result.failures
    assert client.requests
    assert client.requests[0].metadata == {"fixture_id": "ready_requires_post_merge_validation", "model_call_test": "merge_readiness"}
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
