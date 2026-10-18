from __future__ import annotations

import json
from typing import Any


def reported_tool_requests(content: str) -> list[dict[str, Any]]:
    payload = json_object_from_response(content)
    if not isinstance(payload, dict):
        return []
    raw_requests = payload.get("tool_execution_requests")
    if raw_requests is None:
        worker_plan = payload.get("worker_plan")
        if isinstance(worker_plan, dict):
            raw_requests = worker_plan.get("tool_requests")
    if not isinstance(raw_requests, list):
        return []
    requests: list[dict[str, Any]] = []
    for item in raw_requests:
        if not isinstance(item, dict):
            continue
        tool_name = item.get("tool_name", item.get("name"))
        arguments = item.get("arguments", item.get("args"))
        working_directory = item.get("working_directory", ".")
        if isinstance(tool_name, str) and isinstance(arguments, dict) and isinstance(working_directory, str):
            requests.append(
                {
                    "tool_name": tool_name,
                    "arguments": arguments,
                    "working_directory": working_directory,
                }
            )
    return requests


def worker_result_from_response(content: str) -> dict[str, Any]:
    payload = json_object_from_response(content)
    if not isinstance(payload, dict):
        return {}
    worker_result = payload.get("worker_result")
    return worker_result if isinstance(worker_result, dict) else {}


def structured_report_from_response(content: str) -> dict[str, Any]:
    payload = json_object_from_response(content)
    if not isinstance(payload, dict):
        return {}

    worker_result = payload.get("worker_result")
    worker_result = worker_result if isinstance(worker_result, dict) else {}
    worker_plan = payload.get("worker_plan")
    worker_plan = worker_plan if isinstance(worker_plan, dict) else {}
    blocker_report = worker_result.get("blocker_report")
    blocker_report = blocker_report if isinstance(blocker_report, dict) else {}

    report = {
        "execution_notes": _string_list(payload.get("execution_notes")),
        "maintainability_readability_review": _object_or_empty(payload.get("maintainability_readability_review")),
        "plan_risks": _string_list(worker_plan.get("risks")),
        "plan_deferred": _string_list(worker_plan.get("deferred")),
        "worker_findings": _string_list(worker_result.get("findings")),
        "worker_recommendations": _string_list(worker_result.get("recommendations")),
        "follow_up_recommendations": _list_of_objects_or_strings(worker_result.get("follow_up_recommendations")),
        "follow_up_proposals": _list_of_objects_or_strings(worker_result.get("follow_up_proposals")),
        "deferred_themes": _list_of_objects_or_strings(worker_result.get("deferred_themes")),
        "unresolved_questions": _string_list(worker_result.get("unresolved_questions")),
        "blocker_suggested_task_candidate": _object_or_empty(blocker_report.get("suggested_task_candidate")),
    }
    return {key: value for key, value in report.items() if value}


def json_object_from_response(content: str) -> dict[str, Any] | None:
    text = content.strip()
    if not text:
        return None
    try:
        parsed = json.loads(text)
    except json.JSONDecodeError:
        start = text.find("{")
        end = text.rfind("}")
        if start == -1 or end == -1 or end <= start:
            return None
        try:
            parsed = json.loads(text[start : end + 1])
        except json.JSONDecodeError:
            return None
    return parsed if isinstance(parsed, dict) else None


def reported_test_status(reported_result: dict[str, Any], failures: list[str]) -> str:
    status = reported_result.get("test_status")
    if isinstance(status, str) and status in {"not_run", "not_applicable", "passed", "failed", "blocked"}:
        if failures and status == "passed":
            return "blocked"
        return status
    return "blocked" if failures else "not_run"


def reported_list(reported_result: dict[str, Any], key: str) -> list[str]:
    value = reported_result.get(key)
    if not isinstance(value, list):
        return []
    return [str(item) for item in value]


def reported_acceptance_coverage(reported_result: dict[str, Any]) -> list[str]:
    value = reported_result.get("acceptance_criteria_coverage")
    if not isinstance(value, list):
        return []
    coverage: list[str] = []
    for item in value:
        if isinstance(item, str):
            coverage.append(item)
            continue
        if not isinstance(item, dict):
            continue
        criterion = item.get("criterion")
        if isinstance(criterion, str) and criterion.strip():
            coverage.append(criterion)
    return coverage


def reported_failure_records(reported_result: dict[str, Any]) -> list[dict[str, Any]]:
    value = reported_result.get("failure_records")
    if not isinstance(value, list):
        return []
    records: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        error_class = item.get("error_class")
        summary = item.get("summary")
        if not isinstance(error_class, str) or not error_class.strip():
            continue
        records.append(
            {
                **item,
                "error_class": error_class.strip(),
                "source": str(item.get("source") or "worker_result"),
                "retryable": bool(item.get("retryable", True)),
                "operator_action": str(item.get("operator_action") or "request_changes"),
                "summary": summary if isinstance(summary, str) and summary.strip() else error_class.strip(),
            }
        )
    return records


def reported_deliverables(reported_result: dict[str, Any]) -> list[dict[str, Any]]:
    value = reported_result.get("deliverables")
    if not isinstance(value, list):
        return []
    deliverables: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        evidence = item.get("evidence", [])
        deliverables.append(
            {
                "id": str(item.get("id") or f"D{len(deliverables) + 1}"),
                "type": str(item.get("type") or "analysis_report"),
                "description": str(item.get("description") or ""),
                "required": bool(item.get("required", True)),
                "status": str(item.get("status") or "unsatisfied"),
                "evidence": [entry for entry in evidence if isinstance(entry, dict)] if isinstance(evidence, list) else [],
            }
        )
    return deliverables


def reported_validation_obligations(reported_result: dict[str, Any]) -> list[dict[str, Any]]:
    value = reported_result.get("validation_obligations")
    if not isinstance(value, list):
        return []
    obligations: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        evidence = item.get("evidence", [])
        obligations.append(
            {
                "id": str(item.get("id") or ""),
                "status": str(item.get("status") or "unsatisfied"),
                "evidence": [entry for entry in evidence if isinstance(entry, dict)] if isinstance(evidence, list) else [],
            }
        )
    return [item for item in obligations if item["id"]]


def reported_path_expansion_requests(reported_result: dict[str, Any]) -> list[dict[str, Any]]:
    value = reported_result.get("path_expansion_requests")
    if not isinstance(value, list):
        return []
    requests: list[dict[str, Any]] = []
    for item in value:
        if not isinstance(item, dict):
            continue
        requested_paths = item.get("requested_paths", item.get("paths"))
        reason = item.get("reason", item.get("argument"))
        if not isinstance(requested_paths, list) or not isinstance(reason, str):
            continue
        requests.append(
            {
                "requested_paths": [str(path) for path in requested_paths],
                "reason": reason,
                "deliverable_ids": [str(value) for value in item.get("deliverable_ids", [])]
                if isinstance(item.get("deliverable_ids", []), list)
                else [],
                "evidence": [str(value) for value in item.get("evidence", [])]
                if isinstance(item.get("evidence", []), list)
                else [],
            }
        )
    return requests


def reported_blocker_report(reported_result: dict[str, Any]) -> dict[str, Any] | None:
    value = reported_result.get("blocker_report")
    if isinstance(value, dict) and has_actionable_blocker_report(value):
        return value
    return None


def has_actionable_blocker_report(value: dict[str, Any]) -> bool:
    text_fields = [
        "blocker_type",
        "blocked_on",
        "why_worker_cannot_continue",
        "recommended_repair",
    ]
    list_fields = ["evidence"]
    if any(isinstance(value.get(field), str) and value[field].strip() for field in text_fields):
        return True
    if any(_reported_non_empty_string_list(value.get(field)) for field in list_fields):
        return True
    suggested = value.get("suggested_task_candidate")
    if not isinstance(suggested, dict):
        return False
    suggested_text_fields = ["title", "goal", "owner_role"]
    suggested_list_fields = [
        "owned_paths",
        "acceptance_criteria",
        "test_expectations",
        "dependencies",
        "required_capabilities",
        "risk_notes",
    ]
    return any(
        isinstance(suggested.get(field), str) and suggested[field].strip()
        for field in suggested_text_fields
    ) or any(_reported_non_empty_string_list(suggested.get(field)) for field in suggested_list_fields)


def reported_no_change_completion(reported_result: dict[str, Any]) -> bool:
    if reported_blocker_report(reported_result) is not None:
        return False
    if reported_list(reported_result, "failures"):
        return False
    acceptance_coverage = reported_list(reported_result, "acceptance_criteria_coverage")
    if not acceptance_coverage:
        return False
    if reported_result.get("test_status") == "passed":
        return bool(reported_list(reported_result, "tests_run"))
    return reported_result.get("test_status") in {"not_run", "not_applicable"}


def acceptance_coverage(task: dict[str, Any], changed_files: list[str], failures: list[str]) -> list[str]:
    if failures:
        return []
    return [
        f"Pending review: {criterion}"
        for criterion in task["acceptance_criteria"]
        if changed_files
    ]


def result_notes(content: str, reported_result: dict[str, Any]) -> str:
    notes = reported_result.get("notes")
    if isinstance(notes, str) and notes.strip():
        return notes.strip()
    content = content.strip()
    if not content:
        return "Worker model returned no textual summary."
    return content


def _reported_non_empty_string_list(value: Any) -> bool:
    if not isinstance(value, list):
        return False
    return any(isinstance(item, str) and item.strip() for item in value)


def _string_list(value: Any) -> list[str]:
    if not isinstance(value, list):
        return []
    return [item.strip() for item in value if isinstance(item, str) and item.strip()]


def _object_or_empty(value: Any) -> dict[str, Any]:
    return value if isinstance(value, dict) and value else {}


def _list_of_objects_or_strings(value: Any) -> list[Any]:
    if not isinstance(value, list):
        return []
    return [item for item in value if isinstance(item, dict) or (isinstance(item, str) and item.strip())]
