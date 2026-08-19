import json
import os
import shutil
from pathlib import Path

import pytest

from asec.model_clients.codex_cli import CodexCliClient
from asec.model_clients.invocations import list_model_invocation_results
from asec.planning.architecture import create_architecture_package
from asec.planning.architecture_reentry import decide_architecture_reentry
from asec.planning.architecture_reviews import create_architecture_review
from asec.planning.models import ArchitectureReviewCreate, InterviewTurnCreate
from asec.planning.pm import answer_interview_turn, create_interview_turn
from asec.runtime.config import Config
from asec.storage.db import connect, init_db
from tests.planning.test_architecture import approve_project_requirements, make_project, package_create


pytestmark = pytest.mark.skipif(
    os.environ.get("ASEC_RUN_LIVE_MODEL_TESTS") != "1",
    reason="set ASEC_RUN_LIVE_MODEL_TESTS=1 to run real Codex CLI model model_calls",
)


def test_architecture_reentry_live_gate_records_dedicated_model_call(tmp_path):
    config = _live_config(tmp_path)
    init_db(config)
    conn = connect(config)
    try:
        project_id, package_id = _draft_package_with_review_and_answered_clarification(conn, config)

        decision = decide_architecture_reentry(
            conn,
            config,
            project_id,
            review_client=CodexCliClient(sandbox="read-only", timeout_seconds=180),
        )
        invocations = list_model_invocation_results(conn, project_id=project_id, role="architecture_reentry_gate")

        assert decision.should_run is False
        assert decision.reason in {"model_no_rerun", "model_kept_operator_decision"}
        assert decision.package_id == package_id
        assert decision.model_invocation_id is not None
        assert decision.required_changes == []
        assert len(invocations) == 1
        assert invocations[0]["id"] == decision.model_invocation_id
        assert invocations[0]["role"] == "architecture_reentry_gate"
        assert invocations[0]["model"] == "codex-cli"
        assert invocations[0]["exit_code"] == 0
        assert invocations[0]["error_class"] == "none"
        assert json.loads(invocations[0]["metadata"]) == {
            "fixture_id": "runtime_architecture_reentry_gate",
            "model_call_test": "architecture_reentry_gate",
            "run_name": "main_tick",
        }
    finally:
        conn.close()


def _live_config(root: Path) -> Config:
    os.environ["ASEC_DATABASE_BACKEND"] = "sqlite"
    prompts = root / "prompts"
    prompts.mkdir(parents=True)
    shutil.copyfile(
        Path("prompts", "architecture_reentry_gate.md"),
        prompts / "architecture_reentry_gate.md",
    )
    return Config.from_root(root)


def _draft_package_with_review_and_answered_clarification(conn, config) -> tuple[str, str]:
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    package_id = create_architecture_package(conn, config, package_create(project_id))
    create_architecture_review(
        conn,
        config,
        ArchitectureReviewCreate(
            architecture_package_id=package_id,
            reviewer_role="engineering_lead",
            verdict="request_changes",
            findings=["Confirm whether local SQLite still satisfies PM retention expectations."],
            required_changes=["Ask PM whether compact local records are acceptable."],
        ),
    )
    turn_id = create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(
            project_id=project_id,
            question="Are compact local SQLite records acceptable for planning state retention?",
            source=f"architecture_council:{project_id}:1",
        ),
    )
    answer_interview_turn(
        conn,
        config,
        turn_id,
        (
            "Yes. The product remains local-only and compact SQLite records are acceptable; "
            "no retention, integration, security, deployment, observability, package, ADR, "
            "or team-boundary assumptions changed."
        ),
    )
    return project_id, package_id
