"""Retry-plan construction for worker subloop attempts."""

from __future__ import annotations

from typing import Any


def retry_plan(plan: str | dict[str, Any] | list[Any] | None, previous_attempt: dict[str, Any]) -> dict[str, Any]:
    critique = previous_attempt["critique"] or ""
    metadata = previous_attempt.get("metadata") if isinstance(previous_attempt.get("metadata"), dict) else {}
    changed_files = (_string_list(metadata.get("changed_files")) or _string_list(metadata.get("prior_changed_files")))[:8]
    failures = _string_list(metadata.get("failures"))[:3]
    has_failed_changed_attempt = bool(changed_files and failures)
    instruction = (
        "The previous attempt changed files but validation failed. Repair the changed implementation before "
        "rerunning validation; do not only rerun the same failing command unless a trace clearly shows a transient. "
        "Use the previous changed files and failure evidence as the starting point."
        if has_failed_changed_attempt
        else (
            "Address the local engineering-lead critique from the previous subloop attempt. "
            "If the critique names missing or invalid deliverable evidence, repair the worker_result.deliverables "
            "package explicitly; passing code alone is not sufficient for local acceptance."
        )
    )
    retry_context = {
        "retry_of_attempt_id": previous_attempt["id"],
        "retry_of_worker_run_id": previous_attempt["worker_run_id"],
        "critique": critique,
        "instruction": instruction,
        "previous_changed_files": changed_files,
        "previous_failures": [_shorten_failure(failure) for failure in failures],
        "deliverable_evidence_checklist": deliverable_evidence_retry_checklist(critique),
    }
    if isinstance(plan, dict):
        return {**plan, "subloop_retry": retry_context}
    if plan is None:
        return {"subloop_retry": retry_context}
    return {"original_plan": plan, "subloop_retry": retry_context}


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]


def _shorten_failure(value: str, limit: int = 900) -> str:
    text = " ".join(value.split())
    if len(text) <= limit:
        return text
    return text[: limit - 3].rstrip() + "..."


def deliverable_evidence_retry_checklist(critique: str) -> list[str]:
    lines = [line.strip() for line in critique.splitlines() if line.strip()]
    checklist: list[str] = []
    for line in lines:
        if line.startswith("Required deliverable ") or line.startswith("deliverables["):
            checklist.append(f"Resolve review finding: {line}")
    if not checklist:
        return []
    checklist.extend(
        [
            "For each required deliverable, include an id, type, required flag, status, description, and evidence list.",
            "For code/test/tooling deliverables, cite changed_file evidence and passing test_result evidence when tests were required.",
            "For prose_answer or analysis_report deliverables, include prose_artifact, report, or final_answer evidence with concrete text.",
            "Keep unsatisfied or blocked status for any deliverable that is not actually proven, and explain why in evidence or failures.",
        ]
    )
    return checklist
