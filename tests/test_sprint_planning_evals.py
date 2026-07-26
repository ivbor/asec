import json
from pathlib import Path

from asec.config import Config
from asec.db import connect
from asec.evals.sprint_planning_runner import load_fixtures, run_live, run_replay, run_static
from asec.evals.sprint_planning_scoring import score_sprint_planning_output
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.prompt_eval import evaluate_sprint_planner_prompt_file, validate_sprint_planner_output


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_sprint_planner_prompt_contract_is_complete():
    result = evaluate_sprint_planner_prompt_file("prompts/sprint_planner.md")
    assert result.passed, result.missing


def test_sprint_planning_static_eval_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_sprint_planning_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "approved_architecture_to_platform_sprint" in ids
    assert "capability_gap_to_implementation_task" in ids


def test_sprint_planning_scoring_accepts_typical_architecture_to_sprint_outputs():
    config = Config.from_root(".")
    fixtures = {fixture["id"]: fixture for fixture in load_fixtures(config)}
    platform = json.loads(Path("tests/fixtures/sprint_planning_replay_valid_platform.json").read_text(encoding="utf-8"))
    gap = json.loads(Path("tests/fixtures/sprint_planning_replay_valid_gap.json").read_text(encoding="utf-8"))

    platform_score = score_sprint_planning_output(
        fixtures["approved_architecture_to_platform_sprint"],
        platform["output"],
    )
    gap_score = score_sprint_planning_output(
        fixtures["capability_gap_to_implementation_task"],
        gap["output"],
    )

    assert platform_score.passed, platform_score.failures
    assert gap_score.passed, gap_score.failures


def test_sprint_planning_scoring_rejects_invalid_model_output():
    config = Config.from_root(".")
    fixture = next(
        fixture for fixture in load_fixtures(config)
        if fixture["id"] == "approved_architecture_to_platform_sprint"
    )
    record = json.loads(Path("tests/fixtures/sprint_planning_replay_invalid.json").read_text(encoding="utf-8"))

    score = score_sprint_planning_output(fixture, record["output"])

    assert not score.passed
    assert any("sprint_plan invalid" in failure for failure in score.failures)
    assert any("task_candidates[0] invalid" in failure for failure in score.failures)
    assert any("next_action expected" in failure for failure in score.failures)


def test_sprint_planner_output_validator_rejects_incomplete_task_contract():
    result = validate_sprint_planner_output(
        {
            "sprint_plan": {
                "project_id": "project-1",
                "architecture_package_id": "package-1",
                "architecture_revision_id": "revision-1",
                "number": 1,
                "goal": "Build sprint",
            },
            "task_candidates": [
                {
                    "title": "Broad task",
                    "goal": "Do too much",
                    "owner_role": "platform",
                    "owned_paths": [],
                }
            ],
            "capability_review": {
                "required_capabilities": [],
                "known_gaps": [],
                "waiver_recommendations": [],
            },
            "risks": [],
            "next_action": "create_draft_sprint_plan",
        }
    )

    assert not result.passed
    assert "task_candidates[0].acceptance_criteria" in result.missing
    assert "task_candidates[0].test_expectations" in result.missing
    assert "task_candidates[0].owned_paths must not be empty" in result.missing


def test_sprint_planning_replay_scores_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    for name in ["sprint_planning_replay_valid_platform.json", "sprint_planning_replay_valid_gap.json"]:
        source = Path("tests/fixtures") / name
        target_name = name.removeprefix("sprint_planning_replay_valid_")
        (run_dir / target_name).write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert result.passed, result.failures
    assert {score.fixture_id for score in result.scores} == {
        "approved_architecture_to_platform_sprint",
        "capability_gap_to_implementation_task",
    }
    assert {model_error.error_class for model_error in result.model_errors} == {"none"}


def test_sprint_planning_replay_classifies_invalid_output(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/fixtures/sprint_planning_replay_invalid.json")
    (run_dir / "platform.json").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "schema_invalid"
    assert result.model_errors[0].resolution_strategy == "reformulate_task"


def test_sprint_planning_replay_classifies_context_overflow(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    record = {
        "fixture_id": "approved_architecture_to_platform_sprint",
        "exit_code": 1,
        "stderr": "context length exceeded",
        "model": "static",
        "output": "",
    }
    (run_dir / "platform.json").write_text(json.dumps(record), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "context_overflow"
    assert result.model_errors[0].resolution_strategy == "split_task"


def test_sprint_planning_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    prompts = root / "prompts"
    prompts.mkdir()
    (prompts / "sprint_planner.md").write_text(
        Path("prompts/sprint_planner.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "evals" / "sprint_planning" / "fixtures"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(
        Path("evals/sprint_planning/fixtures/approved_architecture_to_platform_sprint.json").read_text(
            encoding="utf-8"
        )
    )
    (fixture_root / "approved_architecture_to_platform_sprint.json").write_text(
        json.dumps(fixture),
        encoding="utf-8",
    )
    output = json.loads(Path("tests/fixtures/sprint_planning_replay_valid_platform.json").read_text(encoding="utf-8"))
    client = StaticClient(json.dumps(output["output"]))

    result = run_live(Config.from_root(root), client, run_name="test")

    assert result.passed, result.failures
    assert client.requests
    assert client.requests[0].metadata == {
        "fixture_id": "approved_architecture_to_platform_sprint",
        "eval": "sprint_planning",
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
    assert row["role"] == "sprint_planner"
    assert row["project_id"] is None
    assert row["error_class"] == "none"
