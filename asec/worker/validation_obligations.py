from __future__ import annotations

import json
from typing import Any

from asec.monitoring.artifacts import read_artifact
from asec.runtime.config import Config
from asec.storage.types import DatabaseConnection

from .storage.repositories import worker_execution as worker_execution_repo


EXECUTABLE_VALIDATION_MARKERS = {
    "pytest",
    "python",
    "npm",
    "pnpm",
    "yarn",
    "make",
    "cargo",
    "go test",
    "ruff",
    "mypy",
    "eslint",
    "vitest",
    "jest",
}


def task_validation_obligations(task: dict[str, Any]) -> list[dict[str, Any]]:
    acceptance = _string_list(task.get("acceptance_criteria"))
    verifiers = [value for value in _string_list(task.get("test_expectations")) if _looks_executable(value)]
    if not verifiers:
        return []
    obligations: list[dict[str, Any]] = []
    for index, criterion in enumerate(acceptance, start=1):
        obligations.append(
            {
                "id": f"VO{index}",
                "acceptance_id": f"AC{index}",
                "acceptance_criterion": criterion,
                "verifiers": verifiers,
                "status": "pending",
                "evidence": [],
            }
        )
    return obligations


def evaluate_validation_obligations(
    *,
    obligations: list[dict[str, Any]],
    reported_obligations: list[dict[str, Any]],
    acceptance_coverage: list[str],
    tests_run: list[str],
    test_status: str,
) -> tuple[list[dict[str, Any]], list[str]]:
    if not obligations:
        return [], []
    reported_by_id = {
        str(item.get("id")): item
        for item in reported_obligations
        if isinstance(item, dict) and str(item.get("id") or "").strip()
    }
    failures: list[str] = []
    evaluated: list[dict[str, Any]] = []
    for obligation in obligations:
        current = dict(obligation)
        obligation_id = str(current.get("id") or "")
        criterion = str(current.get("acceptance_criterion") or "")
        verifiers = _string_list(current.get("verifiers"))
        reported = reported_by_id.get(obligation_id)
        if not verifiers:
            current["status"] = "blocked"
            current["failure"] = "validation obligation has no executable verifier"
        elif _reported_obligation_satisfied(reported, verifiers=verifiers, tests_run=tests_run):
            current["status"] = "satisfied"
            current["evidence"] = _reported_evidence(reported)
        elif (
            criterion in acceptance_coverage
            and test_status == "passed"
            and _verifier_was_run(verifiers, tests_run)
        ):
            current["status"] = "satisfied"
            current["evidence"] = [
                {
                    "type": "test_result",
                    "ref": _matching_test_run(verifiers, tests_run) or tests_run[0],
                    "status": "passed",
                    "source": "tests_run",
                }
            ]
        else:
            current["status"] = "unsatisfied"
            current["failure"] = (
                "validation obligation was not proven by passed verifier evidence: "
                f"{obligation_id} {criterion}"
            )
        if current["status"] != "satisfied":
            failures.append(str(current["failure"]))
        evaluated.append(current)
    return evaluated, failures


def result_validation_obligations(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
) -> list[dict[str, Any]]:
    rows = conn.execute(
        """
        SELECT result_ref
        FROM worker_runs
        WHERE task_id = ?
          AND result_ref IS NOT NULL
        ORDER BY submitted_at DESC, started_at DESC
        """,
        (task_id,),
    ).fetchall()
    for row in rows:
        artifact = worker_execution_repo.get_artifact(conn, str(row["result_ref"]))
        if artifact is None:
            continue
        try:
            payload = json.loads(read_artifact(config, artifact["content_ref"]))
        except (FileNotFoundError, json.JSONDecodeError, TypeError):
            continue
        obligations = payload.get("validation_obligations") if isinstance(payload, dict) else None
        if isinstance(obligations, list):
            return [item for item in obligations if isinstance(item, dict)]
    return []


def _reported_obligation_satisfied(
    reported: dict[str, Any] | None,
    *,
    verifiers: list[str],
    tests_run: list[str],
) -> bool:
    if not isinstance(reported, dict):
        return False
    if str(reported.get("status") or "").lower() not in {"satisfied", "passed"}:
        return False
    evidence = _reported_evidence(reported)
    for item in evidence:
        if str(item.get("status") or "").lower() != "passed":
            continue
        if str(item.get("type") or "") not in {"test_result", "tool_result"}:
            continue
        ref = str(item.get("ref") or "")
        if _verifier_matches_ref(verifiers, ref) and (not tests_run or _test_ref_was_run(ref, tests_run)):
            return True
    return False


def _reported_evidence(reported: dict[str, Any] | None) -> list[dict[str, Any]]:
    if not isinstance(reported, dict):
        return []
    evidence = reported.get("evidence")
    if not isinstance(evidence, list):
        return []
    return [item for item in evidence if isinstance(item, dict)]


def _verifier_was_run(verifiers: list[str], tests_run: list[str]) -> bool:
    return any(_verifier_matches_ref(verifiers, test_run) for test_run in tests_run)


def _matching_test_run(verifiers: list[str], tests_run: list[str]) -> str | None:
    for test_run in tests_run:
        if _verifier_matches_ref(verifiers, test_run):
            return test_run
    return None


def _test_ref_was_run(ref: str, tests_run: list[str]) -> bool:
    return any(_normalize(ref) in _normalize(test_run) or _normalize(test_run) in _normalize(ref) for test_run in tests_run)


def _verifier_matches_ref(verifiers: list[str], ref: str) -> bool:
    normalized_ref = _normalize(ref)
    if not normalized_ref:
        return False
    for verifier in verifiers:
        normalized_verifier = _normalize(verifier)
        if normalized_verifier and (
            normalized_verifier in normalized_ref or normalized_ref in normalized_verifier
        ):
            return True
    return False


def _looks_executable(value: str) -> bool:
    normalized = _normalize(value)
    return any(marker in normalized for marker in EXECUTABLE_VALIDATION_MARKERS)


def _normalize(value: str) -> str:
    # Shell quoting does not change command identity.  Evidence can arrive
    # from a model, a tool trace, or a serialized command list, so comparing
    # the raw spelling would turn equivalent invocations into false missing
    # proof (for example: ``-k 'profile or core'`` vs ``-k profile or core``).
    normalized = " ".join(str(value).lower().replace("'", "").replace('"', "").split())
    parts = normalized.split()
    if len(parts) >= 3 and parts[0].endswith(("python", "python3", "python3.13")) and parts[1:3] == ["-m", "pytest"]:
        return " ".join(["pytest", *parts[3:]])
    if len(parts) >= 3 and "/python" in parts[0] and parts[1:3] == ["-m", "pytest"]:
        return " ".join(["pytest", *parts[3:]])
    return normalized


def _string_list(value: object) -> list[str]:
    if not isinstance(value, list):
        return []
    return [str(item) for item in value if str(item).strip()]
