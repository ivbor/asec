from dataclasses import dataclass, field

import pytest

from asec.model_clients.base import ModelResponse
from asec.model_clients.errors import MODEL_ERROR_CLASSES, classify_model_response
from tests.prompt_contracts.checks import PromptCheckResult


@dataclass(frozen=True)
class Score:
    passed: bool
    failures: list[str] = field(default_factory=list)


@pytest.mark.parametrize(
    ("stderr", "error_class", "retryable", "resolution_strategy"),
    [
        ("invalid api key", "auth_error", False, "ask_human"),
        ("rate limit exceeded", "rate_limited", True, "retry_same_task"),
        ("request timed out", "timeout", True, "retry_same_task"),
        (
            "Error: turn/start failed: Input exceeds the maximum length of 1048576 characters. "
            '(code -32602), data: {"input_error_code":"input_too_large","max_chars":1048576,"actual_chars":1951742}',
            "input_too_large",
            False,
            "split_task",
        ),
        ("context length exceeded", "context_overflow", False, "split_task"),
        ("blocked by safety policy", "policy_blocked", False, "ask_human"),
        ("connection reset by peer", "transport_error", True, "retry_same_task"),
    ],
)
def test_classifies_nonzero_model_errors(stderr, error_class, retryable, resolution_strategy):
    result = classify_model_response(ModelResponse(content="", exit_code=1, stderr=stderr))

    assert result.error_class == error_class
    assert result.retryable is retryable
    assert result.resolution_strategy == resolution_strategy


def test_unknown_nonzero_error_without_markers_is_unknown_model_error():
    result = classify_model_response(ModelResponse(content="", exit_code=2))

    assert result.error_class == "unknown_model_error"
    assert result.retryable is False
    assert result.resolution_strategy == "ask_human"


def test_successful_empty_response_is_empty_output():
    result = classify_model_response(ModelResponse(content="  ", exit_code=0))

    assert result.error_class == "empty_output"
    assert result.retryable is True
    assert result.resolution_strategy == "retry_same_task"


def test_score_invalid_json_is_malformed_output():
    result = classify_model_response(
        ModelResponse(content="{", exit_code=0),
        score=Score(passed=False, failures=["invalid_json: Expecting property name"]),
    )

    assert result.error_class == "malformed_output"
    assert result.retryable is True
    assert result.resolution_strategy == "reformulate_task"


@pytest.mark.parametrize(
    "failures",
    [
        ["schema:sprint_plan.goal"],
        ["sprint_plan invalid: number must be at least 1"],
        ["task_candidates[0] invalid: owner_role is required"],
    ],
)
def test_score_schema_failures_are_schema_invalid(failures):
    result = classify_model_response(
        ModelResponse(content="{}", exit_code=0),
        score=Score(passed=False, failures=failures),
    )

    assert result.error_class == "schema_invalid"
    assert result.retryable is False
    assert result.resolution_strategy == "reformulate_task"


def test_validation_failure_is_schema_invalid():
    result = classify_model_response(
        ModelResponse(content="{}", exit_code=0),
        validation=PromptCheckResult(passed=False, missing=["sprint_plan.goal"]),
    )

    assert result.error_class == "schema_invalid"


def test_score_expectation_failure_is_quality_regression():
    result = classify_model_response(
        ModelResponse(content="{}", exit_code=0),
        score=Score(passed=False, failures=["missing required phrase: capability implementation"]),
    )

    assert result.error_class == "quality_regression"
    assert result.retryable is False
    assert result.resolution_strategy == "reformulate_task"


def test_non_list_score_failures_do_not_break_classification():
    result = classify_model_response(
        ModelResponse(content="{}", exit_code=0),
        score=type("ScoreWithBadFailures", (), {"passed": False, "failures": "bad"})(),
    )

    assert result.error_class == "quality_regression"


def test_successful_response_is_none():
    result = classify_model_response(
        ModelResponse(content="{}", exit_code=0),
        score=Score(passed=True),
    )

    assert result.error_class == "none"
    assert result.retryable is False
    assert result.resolution_strategy == "continue"


def test_all_error_classes_have_coverage_defaults():
    observed = {
        classify_model_response(ModelResponse(content="", exit_code=1, stderr="connection reset")).error_class,
        classify_model_response(ModelResponse(content="", exit_code=1, stderr="invalid api key")).error_class,
        classify_model_response(ModelResponse(content="", exit_code=1, stderr="rate limit")).error_class,
            classify_model_response(ModelResponse(content="", exit_code=1, stderr="timed out")).error_class,
            classify_model_response(ModelResponse(content="", exit_code=130)).error_class,
        classify_model_response(
            ModelResponse(content="", exit_code=1, stderr='{"input_error_code":"input_too_large","max_chars":1,"actual_chars":2}')
        ).error_class,
        classify_model_response(ModelResponse(content="", exit_code=1, stderr="too many tokens")).error_class,
        classify_model_response(ModelResponse(content="", exit_code=1, stderr="safety policy")).error_class,
        classify_model_response(ModelResponse(content="", exit_code=2)).error_class,
        classify_model_response(ModelResponse(content="", exit_code=0)).error_class,
        classify_model_response(
            ModelResponse(content="{", exit_code=0),
            score=Score(passed=False, failures=["invalid_json: bad"]),
        ).error_class,
        classify_model_response(
            ModelResponse(content="{}", exit_code=0),
            score=Score(passed=False, failures=["schema:missing"]),
        ).error_class,
        classify_model_response(
            ModelResponse(content="{}", exit_code=0),
            score=Score(passed=False, failures=["missing required phrase: x"]),
        ).error_class,
        classify_model_response(ModelResponse(content="{}", exit_code=0), score=Score(passed=True)).error_class,
    }

    assert observed == MODEL_ERROR_CLASSES
