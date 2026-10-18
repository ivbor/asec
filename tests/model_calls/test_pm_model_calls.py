import json
from pathlib import Path

from asec.runtime.config import Config
from asec.storage.db import connect
from tests.model_calls.execution_helpers.pm_execution import load_fixtures, run_live, run_replay, run_static
from tests.model_calls.output_checks.pm_output_checks import score_pm_output
from asec.model_clients.base import ModelRequest, ModelResponse


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_pm_static_model_call_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_pm_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "vague_request" in ids
    assert "skip_requirements" in ids
    assert "engineering_lead_questions_stepwise" in ids


def test_pm_output_checks_accepts_valid_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "vague_request")
    record = json.loads(Path("tests/model_calls/records/replay/pm/pm_replay_valid.json").read_text(encoding="utf-8"))
    score = score_pm_output(fixture, record["output"])
    assert score.passed, score.failures


def test_pm_output_checks_rejects_premature_approval():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "vague_request")
    record = json.loads(Path("tests/model_calls/records/replay/pm/pm_replay_invalid.json").read_text(encoding="utf-8"))
    score = score_pm_output(fixture, record["output"])
    assert not score.passed
    assert any("schema:" in failure for failure in score.failures)
    assert any("premature approval" in failure for failure in score.failures)


def test_pm_replay_scores_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/pm/pm_replay_valid.json")
    (run_dir / "vague_request.json").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    result = run_replay(Config.from_root("."), run_path=run_dir)
    assert result.passed, result.failures
    assert result.scores[0].fixture_id == "vague_request"
    assert result.model_errors[0].error_class == "none"


def test_pm_replay_scores_stepwise_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    records = [
        ("engineering_lead_questions_stepwise__initial_gap_triage.json", "pm_step_replay_valid_initial.json"),
        ("engineering_lead_questions_stepwise__operator_supplies_missing_details.json", "pm_step_replay_valid_update.json"),
    ]
    for target, source in records:
        (run_dir / target).write_text((Path("tests/model_calls/records/replay/pm") / source).read_text(encoding="utf-8"), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert result.passed, result.failures
    assert {score.fixture_id for score in result.scores} == {
        "engineering_lead_questions_stepwise::initial_gap_triage",
        "engineering_lead_questions_stepwise::operator_supplies_missing_details",
    }
    assert {model_error.error_class for model_error in result.model_errors} == {"none"}


def test_pm_replay_classifies_invalid_output(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/pm/pm_replay_invalid.json")
    (run_dir / "vague_request.json").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "schema_invalid"
    assert result.model_errors[0].resolution_strategy == "reformulate_task"


def test_pm_replay_classifies_transport_error(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    record = {
        "fixture_id": "vague_request",
        "exit_code": 1,
        "stderr": "rate limit exceeded",
        "model": "static",
        "output": "",
    }
    (run_dir / "vague_request.json").write_text(json.dumps(record), encoding="utf-8")
    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "rate_limited"
    assert result.model_errors[0].retryable is True


def test_pm_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "project_manager.md").write_text(
        Path("prompts/project_manager.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "pm"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(Path("tests/model_calls/fixtures/pm/vague_request.json").read_text(encoding="utf-8"))
    (fixture_root / "vague_request.json").write_text(json.dumps(fixture), encoding="utf-8")
    output = Path("tests/model_calls/records/replay/pm/pm_replay_valid.json").read_text(encoding="utf-8")
    # live clients return only the PM output content, not the replay wrapper.
    content = json.dumps(json.loads(output)["output"])
    client = StaticClient(content)
    result = run_live(Config.from_root(root), client, run_name="test")
    assert result.passed, result.failures
    assert client.requests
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
    assert row["role"] == "project_manager"
    assert row["error_class"] == "none"


def test_pm_live_stepwise_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "project_manager.md").write_text(
        Path("prompts/project_manager.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "pm"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(Path("tests/model_calls/fixtures/pm/engineering_lead_questions_stepwise.json").read_text(encoding="utf-8"))
    (fixture_root / "engineering_lead_questions_stepwise.json").write_text(json.dumps(fixture), encoding="utf-8")
    outputs = [
        json.dumps(json.loads(Path("tests/model_calls/records/replay/pm/pm_step_replay_valid_initial.json").read_text(encoding="utf-8"))["output"]),
        json.dumps(json.loads(Path("tests/model_calls/records/replay/pm/pm_step_replay_valid_update.json").read_text(encoding="utf-8"))["output"]),
    ]

    class StepClient:
        def __init__(self, output_items: list[str]):
            self.output_items = output_items
            self.requests: list[ModelRequest] = []

        async def complete(self, request: ModelRequest) -> ModelResponse:
            self.requests.append(request)
            return ModelResponse(content=self.output_items.pop(0), exit_code=0, model="static")

    client = StepClient(outputs)

    result = run_live(Config.from_root(root), client, run_name="test")

    assert result.passed, result.failures
    assert len(client.requests) == 2
    assert client.requests[0].metadata == {
        "fixture_id": "engineering_lead_questions_stepwise::initial_gap_triage",
        "model_call_test": "pm",
        "step": "initial_gap_triage",
    }
    assert "prior_outputs" in client.requests[1].prompt
    assert "update the requirements package now" in client.requests[1].prompt
    assert len(result.output_paths) == 2
