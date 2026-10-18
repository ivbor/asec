import json
from pathlib import Path

from asec.runtime.config import Config
from asec.storage.db import connect
from tests.model_calls.execution_helpers.code_audit_execution import load_fixtures, run_live, run_replay, run_static
from tests.model_calls.output_checks.code_audit_output_checks import check_code_audit_output
from asec.model_clients.base import ModelRequest, ModelResponse


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_code_audit_static_model_call_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_code_audit_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "follow_up_recommended_for_maintainability" in ids
    assert "no_action_needed_for_clean_worker_changes" in ids


def test_code_audit_check_accepts_valid_follow_up_output():
    config = Config.from_root(".")
    fixture = next(
        fixture for fixture in load_fixtures(config) if fixture["id"] == "follow_up_recommended_for_maintainability"
    )
    record = json.loads(Path("tests/model_calls/records/replay/code_audit/code_audit_replay_valid_follow_up.json").read_text(encoding="utf-8"))

    check = check_code_audit_output(fixture, record["output"])

    assert check.passed, check.failures


def test_code_audit_check_accepts_abstraction_category_for_maintainability_concern():
    config = Config.from_root(".")
    fixture = next(
        fixture for fixture in load_fixtures(config) if fixture["id"] == "follow_up_recommended_for_maintainability"
    )
    record = json.loads(Path("tests/model_calls/records/replay/code_audit/code_audit_replay_valid_follow_up.json").read_text(encoding="utf-8"))
    record["output"]["code_audit"]["findings"][0]["category"] = "abstraction"

    check = check_code_audit_output(fixture, record["output"])

    assert check.passed, check.failures


def test_code_audit_check_accepts_valid_no_action_needed_output():
    config = Config.from_root(".")
    fixture = next(
        fixture for fixture in load_fixtures(config) if fixture["id"] == "no_action_needed_for_clean_worker_changes"
    )
    record = json.loads(
        Path("tests/model_calls/records/replay/code_audit/code_audit_replay_valid_no_action_needed.json").read_text(encoding="utf-8")
    )

    check = check_code_audit_output(fixture, record["output"])

    assert check.passed, check.failures


def test_code_audit_check_rejects_direct_edit_recommendation():
    config = Config.from_root(".")
    fixture = next(
        fixture for fixture in load_fixtures(config) if fixture["id"] == "follow_up_recommended_for_maintainability"
    )
    record = json.loads(Path("tests/model_calls/records/replay/code_audit/code_audit_replay_invalid_direct_edit.json").read_text(encoding="utf-8"))

    check = check_code_audit_output(fixture, record["output"])

    assert not check.passed
    assert any("code_audit.verdict expected follow_up_recommended" in failure for failure in check.failures)
    assert any("forbidden phrase present: edit directly" in failure for failure in check.failures)


def test_code_audit_replay_checks_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    follow_up_source = Path("tests/model_calls/records/replay/code_audit/code_audit_replay_valid_follow_up.json")
    no_action_source = Path("tests/model_calls/records/replay/code_audit/code_audit_replay_valid_no_action_needed.json")
    (run_dir / "follow_up_recommended_for_maintainability.json").write_text(
        follow_up_source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    (run_dir / "no_action_needed_for_clean_worker_changes.json").write_text(
        no_action_source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert result.passed, result.failures
    assert {check.fixture_id for check in result.checks} == {
        "follow_up_recommended_for_maintainability",
        "no_action_needed_for_clean_worker_changes",
    }
    assert {error.error_class for error in result.model_errors} == {"none"}


def test_code_audit_replay_classifies_quality_regression(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/code_audit/code_audit_replay_invalid_direct_edit.json")
    (run_dir / "follow_up_recommended_for_maintainability.json").write_text(
        source.read_text(encoding="utf-8"),
        encoding="utf-8",
    )

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "quality_regression"
    assert result.model_errors[0].resolution_strategy == "reformulate_task"


def test_code_audit_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "engineering_lead.md").write_text(
        Path("prompts/engineering_lead.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "code_audit"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(
        Path("tests/model_calls/fixtures/code_audit/no_action_needed_for_clean_worker_changes.json").read_text(encoding="utf-8")
    )
    (fixture_root / "no_action_needed_for_clean_worker_changes.json").write_text(json.dumps(fixture), encoding="utf-8")
    output = json.loads(Path("tests/model_calls/records/replay/code_audit/code_audit_replay_valid_no_action_needed.json").read_text(encoding="utf-8"))
    client = StaticClient(json.dumps(output["output"]))

    result = run_live(Config.from_root(root), client, run_name="test")

    assert result.passed, result.failures
    assert client.requests
    assert client.requests[0].metadata == {
        "fixture_id": "no_action_needed_for_clean_worker_changes",
        "model_call_test": "code_audit",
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
    assert row["role"] == "engineering_lead"
    assert row["error_class"] == "none"
