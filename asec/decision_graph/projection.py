"""Read-only serial case projection over existing task and worker-run records."""

from __future__ import annotations

import json
from typing import Any

from asec.control.tasks import get_task
from asec.control.states import task_missing_capabilities_without_waiver
from asec.monitoring.artifacts import read_artifact
from asec.runtime.config import Config
from asec.storage.types import DatabaseConnection
from asec.worker.workers import list_worker_runs

from .catalogue import CaseSnapshot, ChoiceProposal, ChoiceValidation, Verification, available_choices, validate_choice


def get_case_projection(conn: DatabaseConnection, config: Config, *, task_id: str) -> dict[str, Any]:
    """Project one serial case from durable records already written by workers."""
    task = get_task(conn, task_id)
    runs = [run for run in list_worker_runs(conn, task_id=task_id) if _is_serial_run(run)]
    latest = runs[-1] if runs else None
    changed_files = _changed_files(conn, config, latest) if latest else []
    repairable_failure = _repairable_run_failure(conn, config, latest)
    unavailable_verifier = _unavailable_verifier(conn, config, task_id=task_id, worker_run_id=latest["id"] if latest else None)
    verification = _latest_verification(
        conn,
        config,
        task_id=task_id,
        worker_run_id=latest["id"] if latest else None,
        fallback_to_task_failure=bool(latest and not changed_files),
    )
    requires_operator_input = _requires_operator_input(latest, changed_files, repairable_failure, verification)
    missing_capabilities = task_missing_capabilities_without_waiver(conn, task_id)
    snapshot = _snapshot(
        task,
        changed_files=changed_files,
        verification=verification,
        missing_capabilities=[*missing_capabilities, *( ["declared_verifier"] if unavailable_verifier else [])],
        stopped=_case_has_operator_stop(conn, task_id=task_id),
        requires_operator_input=requires_operator_input,
        repairable_failure=bool(repairable_failure),
    )
    return {
        "case_id": task_id,
        "task_id": task_id,
        "goal": task["goal"],
        "owned_paths": task["owned_paths"],
        "runs": [
            {"worker_run_id": run["id"], "status": run["status"], "result_ref": run["result_ref"]}
            for run in runs
        ],
        "latest_changed_files": changed_files,
        "verification": verification.value,
        "missing_capabilities": [*missing_capabilities, *( ["declared_verifier"] if unavailable_verifier else [])],
        "requires_operator_input": requires_operator_input,
        "repairable_failure": repairable_failure,
        "history": _case_history(conn, config, task_id=task_id, runs=runs),
        "available_choices": [choice.value for choice in available_choices(snapshot)],
    }


def validate_case_choice(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    choice_id: str,
    reason: str = "",
) -> ChoiceValidation:
    """Validate a proposed choice against the current durable case evidence."""
    task = get_task(conn, task_id)
    runs = [run for run in list_worker_runs(conn, task_id=task_id) if _is_serial_run(run)]
    latest = runs[-1] if runs else None
    repairable_failure = _repairable_run_failure(conn, config, latest)
    unavailable_verifier = _unavailable_verifier(conn, config, task_id=task_id, worker_run_id=latest["id"] if latest else None)
    return validate_choice(
        _snapshot(
            task,
            changed_files=_changed_files(conn, config, latest) if latest else [],
            verification=_latest_verification(
                conn,
                config,
                task_id=task_id,
                worker_run_id=latest["id"] if latest else None,
                fallback_to_task_failure=bool(latest and not _changed_files(conn, config, latest)),
            ),
            missing_capabilities=[
                *task_missing_capabilities_without_waiver(conn, task_id),
                *(["declared_verifier"] if unavailable_verifier else []),
            ],
            stopped=_case_has_operator_stop(conn, task_id=task_id),
            requires_operator_input=_requires_operator_input(
                latest,
                _changed_files(conn, config, latest) if latest else [],
                repairable_failure,
                _latest_verification(
                    conn,
                    config,
                    task_id=task_id,
                    worker_run_id=latest["id"] if latest else None,
                    fallback_to_task_failure=bool(latest and not _changed_files(conn, config, latest)),
                ),
            ),
            repairable_failure=bool(repairable_failure),
        ),
        ChoiceProposal(choice_id=choice_id, reason=reason),
    )


def _snapshot(
    task: Any,
    *,
    changed_files: list[str],
    verification: Verification,
    missing_capabilities: list[str],
    stopped: bool,
    requires_operator_input: bool,
    repairable_failure: bool,
) -> CaseSnapshot:
    return CaseSnapshot(
        has_context=task["context_bundle_id"] is not None,
        has_writable_scope=bool(task["owned_paths"]),
        has_changed_files=bool(changed_files),
        verification=verification,
        repairable_failure=repairable_failure,
        missing_external_prerequisite=bool(missing_capabilities) or requires_operator_input,
        stopped=stopped,
    )


def _is_serial_run(run: dict[str, Any]) -> bool:
    metadata = run.get("metadata")
    return isinstance(metadata, dict) and isinstance(metadata.get("decision_graph"), dict)


def _requires_operator_input(
    run: dict[str, Any] | None,
    changed_files: list[str],
    repairable_failure: str,
    verification: Verification,
) -> bool:
    """A completed no-change work run is evidence, not permission to retry blindly."""
    if run is None or changed_files or not run.get("result_ref"):
        return False
    choice = run.get("metadata", {}).get("decision_graph", {}).get("choice")
    # A retryable tool failure gets one evidence-backed repair. Repeating a
    # no-diff repair failure would be a hidden retry loop, so surface it to the
    # operator instead. Runtime verifier failures remain repairable normally.
    if choice == "repair":
        # A failed runtime verifier is the evidence that authorizes another
        # bounded repair.  Do not fall through to the generic no-change rule:
        # that would incorrectly turn a concrete, repairable test failure into
        # an operator-input request.
        return verification is not Verification.FAILED
    if repairable_failure:
        return False
    return choice in {"implement", "repair"}


def _repairable_run_failure(
    conn: DatabaseConnection,
    config: Config,
    run: dict[str, Any] | None,
) -> str:
    """Return a retryable supervised-tool failure from the latest serial run."""
    if run is None or not isinstance(run.get("result_ref"), str):
        return ""
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (run["result_ref"],)).fetchone()
    if artifact is None:
        return ""
    try:
        payload = json.loads(read_artifact(config, artifact["content_ref"]))
    except (OSError, json.JSONDecodeError):
        return ""
    if not isinstance(payload, dict):
        return ""
    records = payload.get("failure_records")
    if not isinstance(records, list) or not any(
        isinstance(record, dict) and record.get("retryable") is True for record in records
    ):
        return ""
    failures = payload.get("failures")
    return "\n".join(str(item) for item in failures if str(item).strip()) if isinstance(failures, list) else ""


def _changed_files(conn: DatabaseConnection, config: Config, run: dict[str, Any]) -> list[str]:
    result_ref = run.get("result_ref")
    if not isinstance(result_ref, str) or not result_ref:
        return []
    artifact = conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (result_ref,)).fetchone()
    if artifact is None:
        return []
    try:
        payload = json.loads(read_artifact(config, artifact["content_ref"]))
    except (OSError, json.JSONDecodeError):
        return []
    changed = payload.get("changed_files") if isinstance(payload, dict) else []
    return sorted(str(path) for path in changed) if isinstance(changed, list) else []


def _latest_verification(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    worker_run_id: str | None,
    fallback_to_task_failure: bool = False,
) -> Verification:
    rows = conn.execute(
        "SELECT content_ref FROM artifacts WHERE task_id = ? AND artifact_type = 'test_log' ORDER BY created_at, id",
        (task_id,),
    ).fetchall()
    statuses: list[Verification] = []
    for row in rows:
        try:
            payload = json.loads(read_artifact(config, row["content_ref"]))
            if payload.get("decision_graph") is not True:
                continue
            if worker_run_id is not None and payload.get("worker_run_id") != worker_run_id:
                continue
            statuses.append(Verification(str(payload.get("status"))))
        except (OSError, json.JSONDecodeError, ValueError):
            continue
    if not statuses and fallback_to_task_failure:
        rows = conn.execute(
            "SELECT content_ref FROM artifacts WHERE task_id = ? AND artifact_type = 'test_log' ORDER BY created_at DESC, id DESC",
            (task_id,),
        ).fetchall()
        for row in rows:
            try:
                payload = json.loads(read_artifact(config, row["content_ref"]))
                if payload.get("decision_graph") is True:
                    statuses.append(Verification(str(payload.get("status"))))
                    break
            except (OSError, json.JSONDecodeError, ValueError):
                continue
    if not statuses:
        return Verification.ABSENT
    return Verification.FAILED if Verification.FAILED in statuses else Verification.PASSED



def _unavailable_verifier(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    worker_run_id: str | None,
) -> bool:
    rows = conn.execute(
        "SELECT content_ref FROM artifacts WHERE task_id = ? AND artifact_type = 'test_log' ORDER BY created_at, id",
        (task_id,),
    ).fetchall()
    for row in rows:
        try:
            payload = json.loads(read_artifact(config, row["content_ref"]))
        except (OSError, json.JSONDecodeError):
            continue
        if not isinstance(payload, dict) or payload.get("decision_graph") is not True:
            continue
        if worker_run_id is not None and payload.get("worker_run_id") != worker_run_id:
            continue
        if payload.get("error_class") == "dependency_blocked":
            return True
    return False


def _case_history(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    runs: list[dict[str, Any]],
) -> list[dict[str, Any]]:
    """Expose serial evidence in order, without a new case-history table."""
    entries: list[dict[str, Any]] = []
    for run in runs:
        choice = run["metadata"]["decision_graph"].get("choice")
        entries.append({
            "at": run["started_at"],
            "kind": "work",
            "choice": choice,
            "worker_run_id": run["id"],
            "status": run["status"],
            "changed_files": _changed_files(conn, config, run),
        })
    rows = conn.execute(
        "SELECT id, artifact_type, content_ref, created_by, created_at FROM artifacts "
        "WHERE task_id = ? AND created_by IN ('decision_graph', 'decision_graph_verifier', 'decision_graph_operator_stop') "
        "ORDER BY created_at, id",
        (task_id,),
    ).fetchall()
    for row in rows:
        if row["artifact_type"] == "context_bundle":
            entries.append({"at": row["created_at"], "kind": "inspect", "artifact_id": row["id"]})
        elif row["artifact_type"] == "test_log":
            entries.append(_verification_history_entry(config, row))
        elif row["artifact_type"] == "summary" and _is_operator_stop_artifact(row):
            entries.append({"at": row["created_at"], "kind": "stop", "artifact_id": row["id"]})
    order = {"inspect": 0, "work": 1, "verify": 2}
    return sorted(
        entries,
        key=lambda entry: (
            str(entry["at"]), order.get(str(entry["kind"]), 99),
            str(entry.get("artifact_id", entry.get("worker_run_id", ""))),
        ),
    )


def _verification_history_entry(config: Config, row: Any) -> dict[str, Any]:
    entry: dict[str, Any] = {"at": row["created_at"], "kind": "verify", "artifact_id": row["id"], "status": "unreadable"}
    try:
        payload = json.loads(read_artifact(config, row["content_ref"]))
    except (OSError, json.JSONDecodeError):
        return entry
    if isinstance(payload, dict):
        entry.update({
            "status": payload.get("status", "unknown"),
            "command": payload.get("command", []),
            "exit_code": payload.get("exit_code"),
        })
    return entry


def _case_has_operator_stop(conn: DatabaseConnection, *, task_id: str) -> bool:
    return conn.execute(
        "SELECT 1 FROM artifacts WHERE task_id = ? AND artifact_type = 'summary' "
        "AND created_by = 'decision_graph_operator_stop' LIMIT 1",
        (task_id,),
    ).fetchone() is not None


def _is_operator_stop_artifact(row: Any) -> bool:
    return row["created_by"] == "decision_graph_operator_stop"
