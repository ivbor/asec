import json
import os
from pathlib import Path

import pytest

from asec.model_clients.codex_cli import CodexCliClient
from asec.runtime.config import Config
from tests.model_calls.execution_helpers.worker_execution import run_live


pytestmark = pytest.mark.skipif(
    os.environ.get("ASEC_RUN_LIVE_MODEL_TESTS") != "1",
    reason="set ASEC_RUN_LIVE_MODEL_TESTS=1 to run real Codex CLI worker model calls",
)


def test_worker_live_model_chooses_browser_automation_for_frontend_validation(tmp_path):
    config = _single_fixture_config(tmp_path, "frontend_browser_validation_uses_tool")
    client = CodexCliClient(
        model=os.environ.get("ASEC_LIVE_WORKER_MODEL") or os.environ.get("ASEC_CODEX_MODEL"),
        sandbox="workspace-write",
        timeout_seconds=float(os.environ.get("ASEC_LIVE_WORKER_TIMEOUT_SECONDS", "300")),
    )

    result = run_live(config, client, run_name="live-worker-browser-tool-canary")

    assert result.passed, result.failures
    assert [score.fixture_id for score in result.scores] == ["frontend_browser_validation_uses_tool"]
    assert {error.error_class for error in result.model_errors} == {"none"}
    assert len(result.output_paths) == 1
    assert len(result.model_invocation_ids) == 1


def test_worker_live_model_chooses_visual_analysis_for_supplied_visual_evidence(tmp_path):
    config = _single_fixture_config(tmp_path, "frontend_visual_analysis_uses_tool")
    client = CodexCliClient(
        model=os.environ.get("ASEC_LIVE_WORKER_MODEL") or os.environ.get("ASEC_CODEX_MODEL"),
        sandbox="workspace-write",
        timeout_seconds=float(os.environ.get("ASEC_LIVE_WORKER_TIMEOUT_SECONDS", "300")),
    )

    result = run_live(config, client, run_name="live-worker-visual-analysis-tool-canary")

    assert result.passed, result.failures
    assert [score.fixture_id for score in result.scores] == ["frontend_visual_analysis_uses_tool"]
    assert {error.error_class for error in result.model_errors} == {"none"}
    assert len(result.output_paths) == 1
    assert len(result.model_invocation_ids) == 1


def test_worker_live_model_chooses_picture_to_frontend_tool_chain(tmp_path):
    config = _single_fixture_config(tmp_path, "frontend_from_reference_image_tool_chain")
    client = CodexCliClient(
        model=os.environ.get("ASEC_LIVE_WORKER_MODEL") or os.environ.get("ASEC_CODEX_MODEL"),
        sandbox="workspace-write",
        timeout_seconds=float(os.environ.get("ASEC_LIVE_WORKER_TIMEOUT_SECONDS", "300")),
    )

    result = run_live(config, client, run_name="live-worker-picture-frontend-tool-chain")

    assert result.passed, result.failures
    assert [score.fixture_id for score in result.scores] == ["frontend_from_reference_image_tool_chain"]
    assert {error.error_class for error in result.model_errors} == {"none"}
    assert len(result.output_paths) == 1
    assert len(result.model_invocation_ids) == 1


def _single_fixture_config(root: Path, fixture_id: str) -> Config:
    (root / "prompts").mkdir()
    (root / "prompts" / "general_software_engineer.md").write_text(
        Path("prompts/general_software_engineer.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
    fixture_root = root / "tests" / "model_calls" / "fixtures" / "worker"
    fixture_root.mkdir(parents=True)
    fixture = json.loads(Path(f"tests/model_calls/fixtures/worker/{fixture_id}.json").read_text(encoding="utf-8"))
    (fixture_root / f"{fixture_id}.json").write_text(json.dumps(fixture), encoding="utf-8")
    return Config.from_root(root, database_backend="sqlite")
