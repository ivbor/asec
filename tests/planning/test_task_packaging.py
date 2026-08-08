from asec.planning.models import SprintTaskCandidateCreate
from asec.planning.task_packaging import assess_task_packaging, validate_split_task_fallback


def candidate(**overrides):
    data = {
        "sprint_plan_id": "plan-1",
        "project_id": "project-1",
        "title": "Refactor worker validation",
        "goal": "Improve worker result validation maintainability",
        "owner_role": "platform",
        "owned_paths": ["asec/workers.py"],
        "acceptance_criteria": ["worker validation remains correct"],
        "test_expectations": ["pytest tests/test_workers.py"],
        "required_capabilities": ["repository_editing", "automated_testing"],
    }
    data.update(overrides)
    return SprintTaskCandidateCreate(**data)


def test_related_candidates_can_be_grouped_when_scope_and_validation_match():
    first = candidate(owned_paths=["asec/workers.py"], acceptance_criteria=["worker validation remains correct"])
    second = candidate(
        title="Extract worker validation tests",
        owned_paths=["asec/worker_blockers.py"],
        acceptance_criteria=["worker validation handles blocker reports correctly"],
    )

    decision = assess_task_packaging(first, second)

    assert decision.decision == "group"
    assert "owned paths overlap or share a parent" in decision.reasons
    assert "test expectations match" in decision.reasons


def test_unrelated_candidates_are_split_for_parallel_dispatch_safety():
    first = candidate(owned_paths=["asec/workers.py"])
    second = candidate(
        title="Add database status command",
        owner_role="cli",
        owned_paths=["asec/cli.py"],
        acceptance_criteria=["database status command reports active backend"],
        test_expectations=["pytest tests/interfaces/test_sprint_cli.py"],
        required_capabilities=["repository_editing"],
    )

    decision = assess_task_packaging(first, second)

    assert decision.decision == "split"
    assert "owner roles differ" in decision.reasons
    assert "validation commands differ" in decision.reasons


def test_ambiguous_related_candidates_require_review_instead_of_auto_grouping():
    first = candidate(test_expectations=[])
    second = candidate(
        title="Clarify worker result notes",
        owned_paths=["asec/workers.py"],
        acceptance_criteria=["review notes are understandable"],
        test_expectations=[],
    )

    decision = assess_task_packaging(first, second)

    assert decision.decision == "review"
    assert "validation command set is incomplete" in decision.reasons


def test_split_fallback_validation_accepts_explicit_split_rationale():
    first = candidate(risk_notes=["Split rationale: keep worker API changes separate for review focus."])
    second = candidate(
        title="Refine worker result validation",
        owned_paths=["asec/workers.py"],
        acceptance_criteria=["worker validation reports evidence correctly"],
    )

    assert validate_split_task_fallback([first, second]) == []


def test_split_fallback_validation_flags_groupable_candidates_without_rationale():
    first = candidate()
    second = candidate(
        title="Refine worker result validation",
        owned_paths=["asec/workers.py"],
        acceptance_criteria=["worker validation reports evidence correctly"],
    )

    issues = validate_split_task_fallback([first, second])

    assert len(issues) == 1
    assert issues[0].decision == "group"
    assert "groupable candidates need consolidation or explicit split rationale" in issues[0].reasons
