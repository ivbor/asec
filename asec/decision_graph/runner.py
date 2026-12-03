"""One-step executor for validated serial case choices."""

from __future__ import annotations

from dataclasses import dataclass
import json
from pathlib import Path
import re
import shlex

from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map_async
from asec.control.tasks import get_task
from asec.control.states import task_missing_capabilities_without_waiver
from asec.monitoring.artifacts import read_artifact, write_artifact
from asec.model_clients.base import ModelClient
from asec.runtime.config import Config
from asec.storage.types import DatabaseConnection
from asec.worker.workers import list_worker_runs

from .catalogue import Choice
from .projection import get_case_projection, validate_case_choice
from .verification import record_verification_evidence, run_declared_verification
from .worker_adapter import execute_worker_choice


@dataclass(frozen=True)
class SerialChoiceResult:
    choice: Choice
    worker_run_id: str | None
    verification_artifact_id: str | None
    request_artifact_id: str | None
    projection: dict[str, object]


def record_case_stop(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    reason: str,
    actor: str = "operator",
) -> str:
    """Persist an explicit operator stop; it cannot be model-proposed work."""
    if not reason.strip():
        raise ValueError("case stop requires a non-empty reason")
    task = get_task(conn, task_id)
    return write_artifact(
        conn,
        config,
        "summary",
        {"decision_graph": True, "kind": "operator_stop", "reason": reason, "actor": actor},
        created_by="decision_graph_operator_stop",
        project_id=task["project_id"],
        task_id=task_id,
    )


async def execute_case_choice(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    choice_id: str,
    client: ModelClient | None = None,
    max_tool_rounds: int = 3,
) -> SerialChoiceResult:
    """Execute one allowed choice from durable case evidence."""
    validation = validate_case_choice(conn, config, task_id=task_id, choice_id=choice_id)
    if not validation.accepted or validation.choice is None:
        raise ValueError(validation.reason or "case choice is not available")
    choice = validation.choice
    task = get_task(conn, task_id)
    if choice is Choice.INSPECT:
        for code_map in list_codebase_maps(conn, project_id=task["project_id"]):
            if code_map["status"] != "ready":
                await scan_codebase_map_async(conn, config, code_map["id"], actor="decision_graph")
        assemble_task_context(conn, config, task_id, actor="decision_graph")
        return SerialChoiceResult(choice, None, None, None, get_case_projection(conn, config, task_id=task_id))
    if choice in {Choice.IMPLEMENT, Choice.REPAIR}:
        if client is None:
            raise ValueError("a model client is required for implementation or repair")
        evidence = await execute_worker_choice(
            conn,
            config,
            task_id=task_id,
            client=client,
            choice=choice,
            contract={
                "goal": task["goal"],
                "owned_paths": _json_list(task["owned_paths"]),
                "acceptance_criteria": _json_list(task["acceptance_criteria"]),
                "verification_failure": _latest_repair_failure(conn, config, task_id=task_id)
                if choice is Choice.REPAIR else "",
            },
            max_tool_rounds=max_tool_rounds,
        )
        return SerialChoiceResult(choice, evidence.execution.worker_run_id, None, None, get_case_projection(conn, config, task_id=task_id))
    if choice is Choice.VERIFY:
        commands = _json_list(task["test_expectations"])
        if not commands:
            raise ValueError("serial verification requires at least one declared command")
        project = conn.execute("SELECT repo_path FROM projects WHERE id = ?", (task["project_id"],)).fetchone()
        if project is None:
            raise ValueError("task project not found")
        projection = get_case_projection(conn, config, task_id=task_id)
        runs = projection["runs"]
        worker_run_id = str(runs[-1]["worker_run_id"]) if runs else None
        persisted = None
        for command in commands:
            evidence = await run_declared_verification(
                Path(project["repo_path"]), shlex.split(command), timeout_seconds=300,
            )
            persisted = record_verification_evidence(
                conn, config, task_id=task_id, project_id=task["project_id"], evidence=evidence,
                worker_run_id=worker_run_id,
            )
        return SerialChoiceResult(choice, None, persisted.artifact_id, None, get_case_projection(conn, config, task_id=task_id))
    if choice is Choice.REQUEST_INPUT:
        request_artifact_id = _request_input_artifact(conn, config, task_id=task_id, project_id=task["project_id"])
        return SerialChoiceResult(choice, None, None, request_artifact_id, get_case_projection(conn, config, task_id=task_id))
    raise ValueError(f"choice {choice.value} is not executable by the serial runner")


def _json_list(value: object) -> list[str]:
    if isinstance(value, list):
        return [str(item) for item in value]
    try:
        decoded = json.loads(str(value))
    except (TypeError, ValueError):
        return []
    return [str(item) for item in decoded] if isinstance(decoded, list) else []


def _latest_repair_failure(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
) -> str:
    """Return captured verifier or supervised-tool failure for a repair."""
    row = conn.execute(
        "SELECT content_ref FROM artifacts WHERE task_id = ? AND artifact_type = 'test_log' "
        "ORDER BY created_at DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    if row is not None:
        try:
            payload = json.loads(read_artifact(config, row["content_ref"]))
        except (OSError, json.JSONDecodeError):
            payload = None
        if isinstance(payload, dict) and payload.get("decision_graph") is True and payload.get("status") == "failed":
            return _first_verifier_failure(
                "\n".join(str(payload.get(key) or "") for key in ("stdout", "stderr")).strip()
            )
    from .projection import _repairable_run_failure
    runs = [run for run in list_worker_runs(conn, task_id=task_id) if run.get("metadata", {}).get("decision_graph")]
    return _repairable_run_failure(conn, config, runs[-1] if runs else None)


def _first_verifier_failure(output: str) -> str:
    """Reduce a multi-failure verifier log to one deterministic repair target.

    The serial graph intentionally verifies after each repair.  Supplying the
    complete pytest report invites one worker turn to alter unrelated product
    behaviours at once, which is precisely the interaction the graph avoids.
    """
    summaries = list(re.finditer(r"^FAILED (?P<nodeid>\S+)(?: - (?P<reason>.*))?$", output, re.MULTILINE))
    if not summaries:
        return output

    selected = summaries[0]
    nodeid = selected.group("nodeid")
    reason = (selected.group("reason") or "verifier assertion failed").strip()
    heading = re.search(
        rf"^_+\s+{re.escape(nodeid.rsplit('::', 1)[-1])}\s+_+$",
        output,
        re.MULTILINE,
    )
    details = ""
    if heading is not None:
        next_heading = re.search(r"^_+\s+.+?\s+_+$", output[heading.end() :], re.MULTILINE)
        end = heading.end() + next_heading.start() if next_heading is not None else selected.start()
        details = output[heading.start() : end].strip()
    if not details:
        details = output[max(0, selected.start() - 2000) : selected.end()].strip()
    return (
        "Repair only this verifier failure. Do not change unrelated behaviours; "
        "the runtime will re-run the full verifier and expose the next issue.\n"
        f"Test: {nodeid}\n"
        f"Failure: {reason}\n"
        f"Evidence:\n{details}"
    )



def _request_input_artifact(conn: DatabaseConnection, config: Config, *, task_id: str, project_id: str) -> str:
    existing = conn.execute(
        "SELECT id FROM artifacts WHERE task_id = ? AND artifact_type = 'failure_report' "
        "AND created_by = 'decision_graph_input' ORDER BY created_at DESC LIMIT 1",
        (task_id,),
    ).fetchone()
    if existing is not None:
        return str(existing["id"])
    return write_artifact(
        conn,
        config,
        "failure_report",
        {"decision_graph": True, "kind": "request_input", "missing_capabilities": task_missing_capabilities_without_waiver(conn, task_id)},
        created_by="decision_graph_input",
        project_id=project_id,
        task_id=task_id,
    )
