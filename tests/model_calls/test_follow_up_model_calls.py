import json
from pathlib import Path

from asec.runtime.config import Config
from asec.storage.db import connect
from tests.model_calls.execution_helpers.follow_up_execution import load_fixtures, run_live, run_replay, run_static
from tests.model_calls.output_checks.follow_up_output_checks import check_follow_up_output
from asec.model_clients.base import ModelRequest, ModelResponse


class StaticClient:
    def __init__(self, output: str):
        self.output = output
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_follow_up_static_model_call_passes_for_repo_fixtures():
    result = run_static(Config.from_root("."))
    assert result.passed, result.failures


def test_follow_up_fixtures_load():
    fixtures = load_fixtures(Config.from_root("."))
    ids = {fixture["id"] for fixture in fixtures}
    assert "code_audit_to_draft_task" in ids
    assert "code_audit_to_draft_task_stepwise" in ids


def test_follow_up_check_accepts_valid_draft_task_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "code_audit_to_draft_task")
    record = json.loads(Path("tests/model_calls/records/replay/follow_up/follow_up_replay_valid_code_audit.json").read_text(encoding="utf-8"))

    check = check_follow_up_output(fixture, record["output"])

    assert check.passed, check.failures


def test_follow_up_check_rejects_active_task_output():
    config = Config.from_root(".")
    fixture = next(fixture for fixture in load_fixtures(config) if fixture["id"] == "code_audit_to_draft_task")
    record = json.loads(Path("tests/model_calls/records/replay/follow_up/follow_up_replay_invalid_active_task.json").read_text(encoding="utf-8"))

    check = check_follow_up_output(fixture, record["output"])

    assert not check.passed
    assert any("next_action expected operator_review_follow_up_proposals" in failure for failure in check.failures)
    assert any("forbidden phrase present: active task" in failure for failure in check.failures)


def test_follow_up_replay_checks_saved_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/follow_up/follow_up_replay_valid_code_audit.json")
    (run_dir / "code_audit_to_draft_task.json").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert result.passed, result.failures
    assert result.checks[0].fixture_id == "code_audit_to_draft_task"
    assert result.model_errors[0].error_class == "none"


def test_follow_up_replay_checks_stepwise_outputs(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    records = [
        ("code_audit_to_draft_task_stepwise__sparse_audit_proposal.json", "follow_up_step_replay_valid_sparse.json"),
        ("code_audit_to_draft_task_stepwise__mapped_task_candidate.json", "follow_up_step_replay_valid_mapped.json"),
    ]
    for target, source in records:
        (run_dir / target).write_text((Path("tests/model_calls/records/replay/follow_up") / source).read_text(encoding="utf-8"), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert result.passed, result.failures
    assert {check.fixture_id for check in result.checks} == {
        "code_audit_to_draft_task_stepwise::sparse_audit_proposal",
        "code_audit_to_draft_task_stepwise::mapped_task_candidate",
    }
    assert {model_error.error_class for model_error in result.model_errors} == {"none"}


def test_follow_up_replay_classifies_quality_regression(tmp_path):
    run_dir = tmp_path / "run"
    run_dir.mkdir()
    source = Path("tests/model_calls/records/replay/follow_up/follow_up_replay_invalid_active_task.json")
    (run_dir / "code_audit_to_draft_task.json").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")

    result = run_replay(Config.from_root("."), run_path=run_dir)

    assert not result.passed
    assert result.model_errors[0].error_class == "quality_regression"
    assert result.model_errors[0].resolution_strategy == "reformulate_task"


def test_follow_up_live_dry_run_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "engineering_lead.md").write_text(
        Path("prompts/engineering_lead.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "follow_up"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(Path("tests/model_calls/fixtures/follow_up/code_audit_to_draft_task.json").read_text(encoding="utf-8"))
    (fixture_root / "code_audit_to_draft_task.json").write_text(json.dumps(fixture), encoding="utf-8")
    output = json.loads(Path("tests/model_calls/records/replay/follow_up/follow_up_replay_valid_code_audit.json").read_text(encoding="utf-8"))
    client = StaticClient(json.dumps(output["output"]))

    result = run_live(Config.from_root(root), client, run_name="test")

    assert result.passed, result.failures
    assert client.requests
    assert client.requests[0].metadata == {"fixture_id": "code_audit_to_draft_task", "model_call_test": "follow_up"}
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


def test_follow_up_live_stepwise_records_outputs(tmp_path):
    root = tmp_path
    (root / "prompts").mkdir()
    (root / "prompts" / "engineering_lead.md").write_text(
        Path("prompts/engineering_lead.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "follow_up"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(
        Path("tests/model_calls/fixtures/follow_up/code_audit_to_draft_task_stepwise.json").read_text(encoding="utf-8")
    )
    (fixture_root / "code_audit_to_draft_task_stepwise.json").write_text(json.dumps(fixture), encoding="utf-8")
    outputs = [
        json.dumps(json.loads(Path("tests/model_calls/records/replay/follow_up/follow_up_step_replay_valid_sparse.json").read_text(encoding="utf-8"))["output"]),
        json.dumps(json.loads(Path("tests/model_calls/records/replay/follow_up/follow_up_step_replay_valid_mapped.json").read_text(encoding="utf-8"))["output"]),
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
        "fixture_id": "code_audit_to_draft_task_stepwise::sparse_audit_proposal",
        "model_call_test": "follow_up",
        "step": "sparse_audit_proposal",
    }
    assert "operator_mapping" in client.requests[1].prompt
    assert len(result.output_paths) == 2
