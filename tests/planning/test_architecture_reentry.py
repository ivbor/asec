import asyncio
from pathlib import Path

from asec.planning.architecture import approve_architecture_package, create_architecture_decision, create_architecture_package
from asec.planning.architecture_reentry import decide_architecture_reentry
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.planning.architecture_reviews import create_architecture_review
from asec.planning.models import ArchitectureReviewCreate, InterviewTurnCreate
from asec.planning.pm import answer_interview_turn, create_interview_turn
from tests.planning.test_architecture import approve_project_requirements, decision_create, make_project, package_create


class ReentryGateClient:
    def __init__(self, output: str) -> None:
        self.output = output
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(content=self.output, exit_code=0, model="static")


def test_architecture_reentry_allows_first_run(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)

    decision = asyncio.run(decide_architecture_reentry(conn, config, project_id))

    assert decision.should_run is True
    assert decision.reason == "first_run"
    assert decision.package_id is None


def test_architecture_reentry_waits_for_pending_pm_answers(conn, config):
    project_id, package_id = _draft_package_with_review(conn, config)
    create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(
            project_id=project_id,
            question="What retention policy should architecture assume?",
            source=f"architecture_council:{project_id}:1",
        ),
    )

    decision = asyncio.run(decide_architecture_reentry(conn, config, project_id))

    assert decision.should_run is False
    assert decision.reason == "waiting_for_pm_answers"
    assert decision.package_id == package_id


def test_architecture_reentry_requires_model_review_after_answers_and_review_changes(conn, config):
    project_id, package_id = _draft_package_with_review(conn, config)
    turn_id = create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(
            project_id=project_id,
            question="What retention policy should architecture assume?",
            source=f"architecture_council:{project_id}:1",
        ),
    )
    answer_interview_turn(conn, config, turn_id, "Use compact normalized records by default.")

    decision = asyncio.run(decide_architecture_reentry(conn, config, project_id))

    assert decision.should_run is False
    assert decision.reason == "model_review_required"
    assert decision.package_id == package_id


def test_architecture_reentry_requires_answered_pm_clarification_before_model_review(conn, config):
    project_id, package_id = _draft_package_with_review(conn, config)

    decision = asyncio.run(decide_architecture_reentry(conn, config, project_id))

    assert decision.should_run is False
    assert decision.reason == "answered_pm_clarification_required"
    assert decision.package_id == package_id


def test_architecture_reentry_model_can_keep_operator_decision(conn, config):
    _copy_architecture_reentry_gate_prompt(config)
    project_id, package_id = _draft_package_with_answered_clarification(conn, config)
    client = ReentryGateClient(
        '{"decision":"operator_decision","reason":"PM answer confirms existing package.","required_changes":[]}'
    )

    decision = asyncio.run(decide_architecture_reentry(conn, config, project_id, review_client=client))

    assert decision.should_run is False
    assert decision.reason == "model_kept_operator_decision"
    assert decision.package_id == package_id
    assert decision.model_invocation_id is not None
    assert client.requests[0].metadata == {"role": "architecture_reentry_gate", "model_call": "architecture_reentry_gate"}
    assert "pm_clarifications" in client.requests[0].prompt


def test_architecture_reentry_model_can_decide_no_rerun(conn, config):
    _copy_architecture_reentry_gate_prompt(config)
    project_id, package_id = _draft_package_with_answered_clarification(conn, config)
    client = ReentryGateClient(
        '{"decision":"no_rerun","reason":"PM answer confirms existing architecture.","required_changes":[]}'
    )

    decision = asyncio.run(decide_architecture_reentry(conn, config, project_id, review_client=client))

    assert decision.should_run is False
    assert decision.reason == "model_no_rerun"
    assert decision.package_id == package_id
    assert decision.model_invocation_id is not None


def test_architecture_reentry_model_can_request_revision(conn, config):
    _copy_architecture_reentry_gate_prompt(config)
    project_id, package_id = _draft_package_with_answered_clarification(conn, config)
    client = ReentryGateClient(
        '{"decision":"rerun_architecture","reason":"PM answer changes retention architecture.","required_changes":["Update retention assumptions."]}'
    )

    decision = asyncio.run(decide_architecture_reentry(conn, config, project_id, review_client=client))

    assert decision.should_run is True
    assert decision.reason == "model_requested_revision"
    assert decision.package_id == package_id
    assert decision.required_changes == ["Update retention assumptions."]
    assert decision.model_invocation_id is not None


def test_architecture_reentry_does_not_run_after_approval(conn, config):
    project_id, package_id = _draft_package_with_review(conn, config)
    create_architecture_decision(conn, config, decision_create(project_id))
    approve_architecture_package(conn, config, package_id)

    decision = asyncio.run(decide_architecture_reentry(conn, config, project_id))

    assert decision.should_run is False
    assert decision.reason == "already_approved"
    assert decision.package_id == package_id


def test_architecture_reentry_uses_newest_draft_package(conn, config):
    project_id = make_project(conn, config)
    approve_project_requirements(conn, config, project_id)
    create_architecture_package(conn, config, package_create(project_id))
    latest_package_id = create_architecture_package(conn, config, package_create(project_id))
    create_architecture_review(
        conn,
        config,
        ArchitectureReviewCreate(
            architecture_package_id=latest_package_id,
            reviewer_role="engineering_lead",
            verdict="request_changes",
            findings=["Clarify current package."],
            required_changes=["Get PM clarification before approval."],
        ),
    )

    decision = asyncio.run(decide_architecture_reentry(conn, config, project_id))

    assert decision.should_run is False
    assert decision.reason == "answered_pm_clarification_required"
    assert decision.package_id == latest_package_id


def test_architecture_reentry_approval_wins_over_newer_draft(conn, config):
    _copy_architecture_reentry_gate_prompt(config)
    project_id, approved_package_id = _draft_package_with_review(conn, config)
    create_architecture_decision(conn, config, decision_create(project_id))
    approve_architecture_package(conn, config, approved_package_id)
    create_architecture_package(conn, config, package_create(project_id))
    client = ReentryGateClient(
        '{"decision":"rerun_architecture","reason":"A later draft exists.","required_changes":["Rerun."]}'
    )

    decision = asyncio.run(decide_architecture_reentry(conn, config, project_id, review_client=client))

    assert decision.should_run is False
    assert decision.reason == "already_approved"
    assert decision.package_id == approved_package_id
    assert client.requests == []


def _draft_package_with_review(conn, config):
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
            findings=["Clarify PM-owned retention policy."],
            required_changes=["Get PM clarification before approval."],
        ),
    )
    return project_id, package_id


def _draft_package_with_answered_clarification(conn, config):
    project_id, package_id = _draft_package_with_review(conn, config)
    turn_id = create_interview_turn(
        conn,
        config,
        InterviewTurnCreate(
            project_id=project_id,
            question="What retention policy should architecture assume?",
            source=f"architecture_council:{project_id}:1",
        ),
    )
    answer_interview_turn(conn, config, turn_id, "Use compact normalized records by default.")
    return project_id, package_id


def _copy_architecture_reentry_gate_prompt(config):
    config.prompts_dir.mkdir(parents=True, exist_ok=True)
    (config.prompts_dir / "architecture_reentry_gate.md").write_text(
        Path("prompts", "architecture_reentry_gate.md").read_text(encoding="utf-8"),
        encoding="utf-8",
    )
