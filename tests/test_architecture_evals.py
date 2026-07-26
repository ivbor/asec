import json
from pathlib import Path

from asec.config import Config
from asec.db import connect
from asec.evals.architecture_runner import load_fixtures, run_live, run_replay, run_static
from asec.evals.architecture_scoring import score_architecture_output
from asec.model_clients.base import ModelRequest, ModelResponse


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_architecture_static_eval_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_architecture_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "architect_basic" in ids
    assert "engineering_lead_review" in ids


def test_architecture_scoring_accepts_valid_outputs():
    config = Config.from_root(".")
    fixtures = {fixture["id"]: fixture for fixture in load_fixtures(config)}
    architect = json.loads(Path("tests/fixtures/architecture_replay_valid_architect.json").read_text(encoding="utf-8"))
    lead = json.loads(Path("tests/fixtures/architecture_replay_valid_engineering_lead.json").read_text(encoding="utf-8"))

    architect_score = score_architecture_output(fixtures["architect_basic"], architect["output"])
    lead_score = score_architecture_output(fixtures["engineering_lead_review"], lead["output"])

    assert architect_score.passed, architect_score.failures
    assert lead_score.passed, lead_score.failures


def test_architecture_scoring_rejects_invalid_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "architect_basic")
    record = json.loads(Path("tests/fixtures/architecture_replay_invalid.json").read_text(encoding="utf-8"))

    score = score_architecture_output(fixture, record["output"])

    assert not score.passed
    assert any("schema:" in failure for failure in score.failures)
    assert any("next_action expected" in failure for failure in score.failures)


def test_architecture_replay_scores_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    for name in ["architecture_replay_valid_architect.json", "architecture_replay_valid_engineering_lead.json"]:
        source = Path("tests/fixtures") / name
        target_name = name.removeprefix("architecture_replay_valid_")
        (run_dir / target_name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert result.passed, result.failures
    assert {score.fixture_id for score in result.scores} == {"architect_basic", "engineering_lead_review"}
    assert {model_error.error_class for model_error in result.model_errors} == {"none"}


def test_architecture_replay_classifies_invalid_output(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/fixtures/architecture_replay_invalid.json")
    (run_dir / "architect_basic.json").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "schema_invalid"
    assert result.model_errors[0].resolution_strategy == "reformulate_task"


def test_architecture_replay_classifies_policy_block(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    record = {
        "fixture_id": "architect_basic",
        "exit_code": 1,
        "stderr": "blocked by safety policy",
        "model": "static",
        "output": "",
    }
    (run_dir / "architect_basic.json").write_text(json.dumps(record), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "policy_blocked"
    assert result.model_errors[0].resolution_strategy == "ask_human"


def test_architecture_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    prompts = root / "prompts"
    prompts.mkdir()
    for name in ["software_architect.md", "engineering_lead.md"]:
        (prompts / name).write_text(Path("prompts", name).read_text(encoding="utf-8"), encoding="utf-8")
    fixture_root = root / "evals" / "architecture" / "fixtures"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(Path("evals/architecture/fixtures/architect_basic.json").read_text(encoding="utf-8"))
    (fixture_root / "architect_basic.json").write_text(json.dumps(fixture), encoding="utf-8")
    output = json.loads(Path("tests/fixtures/architecture_replay_valid_architect.json").read_text(encoding="utf-8"))
    client = StaticClient(json.dumps(output["output"]))

    result = run_live(Config.from_root(root), client, run_name="test")

    assert result.passed, result.failures
    assert client.requests
    assert client.requests[0].metadata == {
        "fixture_id": "architect_basic",
        "eval": "architecture",
        "role": "software_architect",
    }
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
    assert row["role"] == "software_architect"
    assert row["error_class"] == "none"
