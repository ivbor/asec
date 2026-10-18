from __future__ import annotations

from typing import Any


def replan_contract_deficit(
    review: dict[str, Any],
    retry_internal_task_ids: list[str],
) -> list[dict[str, Any]]:
    retry_ids = {str(task_id) for task_id in retry_internal_task_ids if str(task_id).strip()}
    ledger = review.get("parent_contract_ledger") if isinstance(review, dict) else None
    entries = ledger.get("acceptance") if isinstance(ledger, dict) else None
    if not isinstance(entries, list):
        return _ownership_deficit(review, retry_ids)

    unassigned_ids = {
        str(item)
        for item in ledger.get("unassigned_acceptance_ids", [])
        if isinstance(item, str) and item.strip()
    }
    deficit: list[dict[str, Any]] = []
    for entry in entries:
        if not isinstance(entry, dict):
            continue
        entry_id = str(entry.get("id") or "")
        task_ids = _entry_task_ids(entry)
        include = bool(retry_ids & task_ids) or entry_id in unassigned_ids
        if not include:
            continue
        text = str(entry.get("text") or "").strip()
        if not entry_id or not text:
            continue
        deficit.append(
            {
                "id": entry_id,
                "text": text,
                "status": entry.get("status"),
                "blocked_task_ids": _string_list(entry.get("blocked_task_ids")),
                "implementation_task_ids": _string_list(entry.get("implementation_task_ids")),
                "implemented_task_ids": _string_list(entry.get("implemented_task_ids")),
                "parent_validation_task_ids": _string_list(entry.get("parent_validation_task_ids")),
                "required_for_replan": True,
            }
        )
    return _dedupe_by_id_or_text(deficit) or _ownership_deficit(review, retry_ids)


def replan_acceptance_texts(review: dict[str, Any], retry_internal_task_ids: list[str]) -> list[str]:
    return [entry["text"] for entry in replan_contract_deficit(review, retry_internal_task_ids)]


def replan_acceptance_id_map(review: dict[str, Any], retry_internal_task_ids: list[str]) -> dict[str, str]:
    return {
        entry["text"]: entry["id"]
        for entry in replan_contract_deficit(review, retry_internal_task_ids)
        if isinstance(entry.get("id"), str) and isinstance(entry.get("text"), str)
    }


def missing_replan_contract_reason(
    review: dict[str, Any],
    retry_internal_task_ids: list[str],
    team_tasks: list[dict[str, Any]],
) -> str | None:
    retry_ids = {str(task_id) for task_id in retry_internal_task_ids if str(task_id).strip()}
    if not retry_ids:
        return None
    if replan_contract_deficit(review, list(retry_ids)):
        return None
    for task in team_tasks:
        if str(task.get("id") or "") not in retry_ids:
            continue
        metadata = task.get("metadata")
        if not isinstance(metadata, dict):
            continue
        contract = metadata.get("validation_contract")
        if not isinstance(contract, dict):
            continue
        if _string_list(contract.get("parent_acceptance_owned")):
            return None
    return (
        "missing_legacy_validation_contract: retry task(s) lack parent acceptance ownership metadata; "
        "repair the retry slice contract before model replanning"
    )


def _entry_task_ids(entry: dict[str, Any]) -> set[str]:
    ids: set[str] = set()
    for key in (
        "blocked_task_ids",
        "implementation_task_ids",
        "implemented_task_ids",
        "parent_validation_task_ids",
        "proof_obligation_task_ids",
    ):
        ids.update(_string_list(entry.get(key)))
    return ids


def _ownership_deficit(review: dict[str, Any], retry_ids: set[str]) -> list[dict[str, Any]]:
    ownership = review.get("validation_ownership") if isinstance(review, dict) else None
    if not isinstance(ownership, dict):
        return []
    deficit: list[dict[str, Any]] = []
    for task_id, payload in ownership.items():
        if retry_ids and str(task_id) not in retry_ids:
            continue
        if not isinstance(payload, dict):
            continue
        for criterion in _string_list(payload.get("parent_acceptance_owned")):
            deficit.append(
                {
                    "id": "",
                    "text": criterion,
                    "status": payload.get("status"),
                    "blocked_task_ids": [str(task_id)] if payload.get("status") in {"blocked", "failed"} else [],
                    "implementation_task_ids": [str(task_id)],
                    "implemented_task_ids": [],
                    "parent_validation_task_ids": [],
                    "required_for_replan": True,
                }
            )
    return _dedupe_by_id_or_text(deficit)


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if isinstance(item, str) and item.strip()]


def _dedupe_by_id_or_text(entries: list[dict[str, Any]]) -> list[dict[str, Any]]:
    seen: set[str] = set()
    result: list[dict[str, Any]] = []
    for entry in entries:
        key = str(entry.get("id") or entry.get("text") or "")
        if not key or key in seen:
            continue
        result.append(entry)
        seen.add(key)
    return result
