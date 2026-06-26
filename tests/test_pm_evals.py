import json
from pathlib import Path

from asec.config import Config
from asec.evals.pm_runner import load_fixtures, run_live, run_replay, run_static
from asec.evals.pm_scoring import score_pm_output
from asec.model_clients.base import ModelRequest, ModelResponse


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_pm_static_eval_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_pm_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "vague_request" in ids
    assert "skip_requirements" in ids


def test_pm_scoring_accepts_valid_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "vague_request")
    record = json.loads(Path("tests/fixtures/pm_replay_valid.json").read_text(encoding="utf-8"))
    score = score_pm_output(fixture, record["output"])
    assert score.passed, score.failures


def test_pm_scoring_rejects_premature_approval():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "vague_request")
    record = json.loads(Path("tests/fixtures/pm_replay_invalid.json").read_text(encoding="utf-8"))
    score = score_pm_output(fixture, record["output"])
    assert not score.passed
    assert any("schema:" in failure for failure in score.failures)
    assert any("premature approval" in failure for failure in score.failures)


def test_pm_replay_scores_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/fixtures/pm_replay_valid.json")
    (run_dir / "vague_request.json").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")
    result = run_replay(Config.from_root("."), run_path=run_dir)
    assert result.passed, result.failures
    assert result.scores[0].fixture_id == "vague_request"


def test_pm_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "project_manager.md").write_text(
        Path("prompts/project_manager.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "evals" / "pm" / "fixtures"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(Path("evals/pm/fixtures/vague_request.json").read_text(encoding="utf-8"))
    (fixture_root / "vague_request.json").write_text(json.dumps(fixture), encoding="utf-8")
    output = Path("tests/fixtures/pm_replay_valid.json").read_text(encoding="utf-8")
    # live clients return only the PM output content, not the replay wrapper.
    content = json.dumps(json.loads(output)["output"])
    client = StaticClient(content)
    result = run_live(Config.from_root(root), client, run_name="test")
    assert result.passed, result.failures
    assert client.requests
    assert (root / result.output_paths[0]).exists()

