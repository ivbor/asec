from __future__ import annotations

from dataclasses import dataclass
from typing import Any


MODEL_ERROR_CLASSES = {
    "none",
    "transport_error",
    "interrupted",
    "auth_error",
    "rate_limited",
    "timeout",
    "input_too_large",
    "context_overflow",
    "empty_output",
    "malformed_output",
    "schema_invalid",
    "policy_blocked",
    "quality_regression",
    "unknown_model_error",
}

_DEFAULTS = {
    "none": (False, "continue"),
    "transport_error": (True, "retry_same_task"),
    "interrupted": (True, "retry_same_task"),
    "auth_error": (False, "ask_human"),
    "rate_limited": (True, "retry_same_task"),
    "timeout": (True, "retry_same_task"),
    "input_too_large": (False, "split_task"),
    "context_overflow": (False, "split_task"),
    "empty_output": (True, "retry_same_task"),
    "malformed_output": (True, "reformulate_task"),
    "schema_invalid": (False, "reformulate_task"),
    "policy_blocked": (False, "ask_human"),
    "quality_regression": (False, "reformulate_task"),
    "unknown_model_error": (False, "ask_human"),
}

_AUTH_MARKERS = [
    "unauthorized",
    "authentication",
    "invalid api key",
    "invalid_api_key",
    "permission denied",
    "forbidden",
]

_RATE_LIMIT_MARKERS = [
    "rate limit",
    "rate_limit",
    "too many requests",
    "quota exceeded",
    "throttle",
]

_TIMEOUT_MARKERS = [
    "timeout",
    "timed out",
    "deadline exceeded",
]

_INPUT_TOO_LARGE_MARKERS = [
    "input_too_large",
    "input exceeds the maximum length",
    "input exceeds maximum length",
    "max_chars",
    "actual_chars",
]

_CONTEXT_MARKERS = [
    "context length",
    "context_length",
    "context window",
    "maximum context",
    "token limit",
    "too many tokens",
]

_POLICY_MARKERS = [
    "policy",
    "safety",
    "refused",
    "content filter",
    "blocked",
]


@dataclass(frozen=True)
class ModelErrorClassification:
    error_class: str
    retryable: bool
    resolution_strategy: str
    reason: str


def classify_model_response(
    response: Any,
    *,
    validation: Any | None = None,
    score: Any | None = None,
) -> ModelErrorClassification:
    exit_code = int(getattr(response, "exit_code", 0))
    stderr = str(getattr(response, "stderr", "") or "")
    content = str(getattr(response, "content", "") or "")
    text = f"{stderr}\n{content}".lower()

    if exit_code != 0:
        if exit_code == 130:
            return _classification("interrupted", "model invocation process was interrupted before completion")
        if _contains_any(text, _AUTH_MARKERS):
            return _classification("auth_error", "model invocation failed authentication or authorization")
        if _contains_any(text, _INPUT_TOO_LARGE_MARKERS):
            return _classification("input_too_large", "model invocation input exceeded provider request size limits")
        if _contains_any(text, _RATE_LIMIT_MARKERS):
            return _classification("rate_limited", "model provider reported rate limit or quota pressure")
        if _contains_any(text, _TIMEOUT_MARKERS):
            return _classification("timeout", "model invocation timed out")
        if _contains_any(text, _CONTEXT_MARKERS):
            return _classification("context_overflow", "model input exceeded context or token limits")
        if _contains_any(text, _POLICY_MARKERS):
            return _classification("policy_blocked", "model provider blocked or refused the request")
        if stderr:
            return _classification("transport_error", "model invocation failed before usable output")
        return _classification("unknown_model_error", "model invocation failed without a known error marker")

    if not content.strip():
        return _classification("empty_output", "model invocation returned no content")

    score_failures = _failures(score)
    if _has_failure_prefix(score_failures, "invalid_json"):
        return _classification("malformed_output", "model output was not parseable as required JSON")
    if _has_failure_prefix(score_failures, "schema:") or _has_invalid_model_payload(score_failures):
        return _classification("schema_invalid", "model output failed deterministic schema or model validation")
    if score is not None and getattr(score, "passed", True) is False:
        return _classification("quality_regression", "model output failed deterministic model-call test expectations")

    if validation is not None and getattr(validation, "passed", True) is False:
        return _classification("schema_invalid", "model output failed deterministic prompt validation")

    return _classification("none", "model invocation and validation succeeded")


def _classification(error_class: str, reason: str) -> ModelErrorClassification:
    retryable, resolution_strategy = _DEFAULTS[error_class]
    return ModelErrorClassification(
        error_class=error_class,
        retryable=retryable,
        resolution_strategy=resolution_strategy,
        reason=reason,
    )


def _contains_any(value: str, markers: list[str]) -> bool:
    return any(marker in value for marker in markers)


def _failures(score: Any | None) -> list[str]:
    if score is None:
        return []
    failures = getattr(score, "failures", [])
    if isinstance(failures, list):
        return [str(failure) for failure in failures]
    return []


def _has_failure_prefix(failures: list[str], prefix: str) -> bool:
    return any(failure.startswith(prefix) for failure in failures)


def _has_invalid_model_payload(failures: list[str]) -> bool:
    return any(" invalid:" in failure for failure in failures)
