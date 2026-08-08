import os
import json
from pathlib import Path

import pytest

from asec.runtime.config import Config
from asec.storage.db import connect
from tests.model_calls.execution_helpers.failure_triage_execution import run_live as run_failure_triage_live
from tests.model_calls.execution_helpers.merge_readiness_execution import run_live as run_merge_readiness_live
from asec.model_clients.codex_cli import CodexCliClient


pytestmark = pytest.mark.skipif(
    os.environ.get("ASEC_RUN_LIVE_MODEL_TESTS") != "1",
    reason="set ASEC_RUN_LIVE_MODEL_TESTS=1 to run real Codex CLI model model_calls",
)


def test_phase7_live_model_merge_readiness_model_call_records_and_passes():
    config = Config.from_root(".")

    result = run_merge_readiness_live(
        config,
        CodexCliClient(sandbox="workspace-write"),
        run_name="live-phase7-pytest",
    )

    assert result.passed, result.failures
    assert len(result.output_paths) == 2
    assert len(result.model_invocation_ids) == 2
    assert {error.error_class for error in result.model_errors} == {"none"}
    for output_path in result.output_paths:
        assert Path(output_path).exists()
    _assert_invocations_recorded(config, result.model_invocation_ids, test_name="merge_readiness")


def test_phase7_live_model_failure_triage_model_call_records_and_passes():
    config = Config.from_root(".")

    result = run_failure_triage_live(
        config,
        CodexCliClient(sandbox="workspace-write"),
        run_name="live-phase7-pytest",
    )

    assert result.passed, result.failures
    assert len(result.output_paths) == 3
    assert len(result.model_invocation_ids) == 3
    assert {error.error_class for error in result.model_errors} == {"none"}
    for output_path in result.output_paths:
        assert Path(output_path).exists()
    _assert_invocations_recorded(config, result.model_invocation_ids, test_name="failure_triage")


def test_phase7_live_model_end_to_end_model_call_chain_passes():
    config = Config.from_root(".")
    client = CodexCliClient(sandbox="workspace-write")

    merge_result = run_merge_readiness_live(config, client, run_name="live-phase7-e2e")
    triage_result = run_failure_triage_live(config, client, run_name="live-phase7-e2e")

    assert merge_result.passed, merge_result.failures
    assert triage_result.passed, triage_result.failures
    assert [check.fixture_id for check in merge_result.checks] == [
        "conflict_requires_failure_triage",
        "ready_requires_post_merge_validation",
    ]
    assert [check.fixture_id for check in triage_result.checks] == [
        "merge_conflict_report",
        "no_failures_for_ready_check",
        "ownership_and_test_failures",
    ]
    assert {error.error_class for error in merge_result.model_errors + triage_result.model_errors} == {"none"}
    _assert_invocations_recorded(
        config,
        merge_result.model_invocation_ids + triage_result.model_invocation_ids,
        test_name=None,
    )


def _assert_invocations_recorded(config: Config, invocation_ids: list[str], *, test_name: str | None) -> None:
    conn = connect(config)
    try:
        for invocation_id in invocation_ids:
            row = conn.execute(
                "SELECT * FROM model_invocation_results WHERE id = ?",
                (invocation_id,),
            ).fetchone()
            assert row is not None
            assert row["role"] == "engineering_lead"
            assert row["error_class"] == "none"
            if test_name is not None:
                assert json.loads(row["metadata"])["model_call_test"] == test_name
    finally:
        conn.close()
