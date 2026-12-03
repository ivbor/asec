from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time
from pathlib import Path

import pytest

from asec.benchmarking import (
    build_brief_audit_prompt,
    get_project_benchmark_snapshot,
    normalize_brief_audit,
    summarize_brief_audits,
    summarize_task_benchmark,
    summarize_task_calibration,
)
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.decision_graph import execute_case_choice, get_case_projection
from asec.model_clients.codex_cli import CodexCliClient

FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "benchmark_tasks"


pytestmark = pytest.mark.skipif(
    os.environ.get("ASEC_RUN_LIVE_MODEL_TESTS") != "1",
    reason="set ASEC_RUN_LIVE_MODEL_TESTS=1 to run real Codex CLI benchmark tasks",
)


def _copy_worker_prompt(config) -> None:
    source = Path(__file__).resolve().parents[2] / "prompts" / "general_software_engineer.md"
    (config.prompts_dir / "general_software_engineer.md").write_text(source.read_text(encoding="utf-8"), encoding="utf-8")


def test_live_codex_executes_selected_benchmark_task_fixtures(conn, config):
    _copy_worker_prompt(config)
    model = os.environ.get("ASEC_LIVE_E2E_MODEL") or os.environ.get("ASEC_CODEX_MODEL")
    assert model and model.strip(), "set ASEC_LIVE_E2E_MODEL or ASEC_CODEX_MODEL to pin the live benchmark model"
    model = model.strip()
    timeout_seconds = float(os.environ.get("ASEC_LIVE_E2E_TIMEOUT_SECONDS", "1800"))
    heartbeat_seconds = float(os.environ.get("ASEC_LIVE_MODEL_HEARTBEAT_SECONDS", "30"))
    max_seconds = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_SECONDS", "7200"))
    max_tokens = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_TOKENS", "2000000"))
    max_tick_tokens = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_TICK_TOKENS", "300000"))
    max_tool_rounds = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_TOOL_ROUNDS", "12"))
    max_repairs = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_REPAIRS", "1"))
    run_brief_audit = os.environ.get("ASEC_LIVE_BENCHMARK_BRIEF_AUDIT", "1") == "1"
    audit_model = os.environ.get("ASEC_LIVE_BENCHMARK_AUDIT_MODEL", "gpt-6.1-sol")
    use_brief_work_map = os.environ.get("ASEC_LIVE_BENCHMARK_BRIEF_WORK_MAP", "0") == "1"
    work_map_model = os.environ.get("ASEC_LIVE_BENCHMARK_WORK_MAP_MODEL", "gpt-6.1-sol")
    fixture_names = _live_benchmark_fixture_names()
    trials = _live_benchmark_trials()
    benchmark_records = []

    for fixture_name, trial in ((name, run) for name in fixture_names for run in range(1, trials + 1)):
        started = time.perf_counter()
        fixture = _load_fixture(fixture_name)
        _assert_acceptance_evidence(fixture, fixture_name=fixture_name)
        print(f"\n[live-benchmark] start {fixture_name} trial={trial}/{trials}", flush=True)
        target_repo = _copy_live_target_repo(config.root, fixture_name, trial=trial)
        work_map = ""
        if use_brief_work_map:
            work_map = _run_brief_work_map(
                fixture=fixture, target_repo=target_repo, model=work_map_model, timeout_seconds=timeout_seconds,
            )
            print(f"[live-benchmark] work-map fixture={fixture_name} chars={len(work_map)}", flush=True)
        task_goal = fixture["task"] + (f"\n\nPre-edit delivery map (advisory):\n{work_map}" if work_map else "")
        project_id = create_project(
            conn,
            config,
            ProjectCreate(f"Live benchmark: {fixture['title']} [{trial}/{trials}]", task_goal, str(target_repo)),
        )
        task_id = create_task(
            conn,
            config,
            TaskCreate(
                project_id=project_id,
                title=fixture["title"],
                goal=task_goal,
                owner_role="software_engineer",
                owned_paths=fixture["owned_paths"],
                acceptance_criteria=fixture["acceptance_criteria"],
                test_expectations=fixture["test_expectations"],
            ),
        )
        worker_run_ids: list[str] = []
        projection = get_case_projection(conn, config, task_id=task_id)
        stop_reason: str | None = None
        previous_progress: dict[str, object] | None = None
        print(
            f"[live-benchmark] config max_seconds={max_seconds} max_tokens={max_tokens} "
            f"max_tick_tokens={max_tick_tokens} tool_rounds={max_tool_rounds} model={model} "
            f"heartbeat_seconds={heartbeat_seconds} execution=serial_decision_graph",
            flush=True,
        )
        for step_number in range(1, 4 + 2 * max_repairs):
            elapsed_before_tick = time.perf_counter() - started
            if max_seconds > 0 and elapsed_before_tick >= max_seconds:
                stop_reason = "elapsed_budget_exhausted"
                break
            choices = projection["available_choices"]
            if choices == ["stop"]:
                break
            choice_id = str(choices[0])
            if choice_id == "verify":
                _materialize_verifier_specs(fixture_name, target_repo)
            client = (
                CodexCliClient(model=model, timeout_seconds=timeout_seconds)
                if choice_id in {"implement", "repair"} else None
            )
            result = asyncio.run(execute_case_choice(
                conn, config, task_id=task_id, choice_id=choice_id,
                client=client, max_tool_rounds=max_tool_rounds,
            ))
            if result.worker_run_id is not None:
                worker_run_ids.append(result.worker_run_id)
            projection = result.projection
            conn.commit()
            progress = _live_progress_snapshot(conn, project_id=project_id, projection=projection)
            tick_tokens = _live_progress_tick_tokens(progress, previous_progress)
            elapsed_seconds = time.perf_counter() - started
            print(
                "[live-benchmark] step="
                f"{step_number} choice={choice_id} verification={projection['verification']} "
                f"tokens={progress['tokens']} tick_tokens={tick_tokens} "
                f"elapsed_seconds={elapsed_seconds:.1f} model_calls={progress['model_calls']} "
                f"worker_rounds={progress['worker_rounds']} tools={progress['tools']} "
                f"team_tasks={progress['team_tasks']}",
                flush=True,
            )
            stop_reason = _live_benchmark_budget_stop_reason(
                progress, None,
                elapsed_seconds=elapsed_seconds,
                max_seconds=max_seconds,
                max_tokens=max_tokens,
                max_tick_tokens=max_tick_tokens,
            )
            if stop_reason is not None:
                break
            previous_progress = progress
            if choice_id == "request_input":
                stop_reason = "request_input_required"
                break
            if projection["available_choices"] == ["stop"]:
                break
        else:
            stop_reason = "repair_budget_exhausted"

        assert stop_reason is None, {"stop_reason": stop_reason, "verification": projection["verification"]}
        assert projection["available_choices"] == ["stop"]
        assert worker_run_ids, "serial benchmark did not produce worker runs"

        repo_changed_files = _repo_changed_files(target_repo)
        produced_files = sorted(set(projection["latest_changed_files"]) | set(repo_changed_files))
        assert not any(path == "specs" or path.startswith("specs/") for path in produced_files), produced_files
        assert _expected_owned_artifacts(fixture, produced_files)

        completed = _run_specs(target_repo)
        assert completed.returncode == 0, completed.stdout + completed.stderr

        brief_audit = None
        if run_brief_audit:
            brief_audit = _run_independent_brief_audit(
                fixture=fixture,
                target_repo=target_repo,
                model=audit_model,
                timeout_seconds=timeout_seconds,
            )
            print(
                "[live-benchmark] brief-audit "
                f"fixture={fixture_name} score={brief_audit['score']} "
                f"verdict={brief_audit['verdict']} confidence={brief_audit['confidence']}",
                flush=True,
            )

        conn.commit()

        persisted = get_project_benchmark_snapshot(conn, config, project_id=project_id)
        band = fixture["benchmark"].get("expected_token_band")

        activity = persisted["project_activity"]
        worker_rounds = activity["worker_rounds"]
        total_tokens = activity["total_tokens"]
        assert total_tokens > 0
        calibration = _token_calibration_status(total_tokens, band)

        benchmark_records.append(
            {
                "fixture_id": fixture["id"],
                "trial": trial,
                "kind": fixture["kind"],
                "passed": True,
                "duration_ms": round((time.perf_counter() - started) * 1000),
                "model_invocations": activity["model_calls"],
                "tool_requests": activity["tool_executions"],
                "changed_files": produced_files,
                "tokens": total_tokens,
                "worker_round_count": worker_rounds["round_count"],
                "worker_round_tokens": worker_rounds["total_tokens"],
                "max_worker_round_tokens": worker_rounds["max_round_tokens"],
                "expected_token_band": band,
                "token_band_status": _token_band_status(total_tokens, band),
                "calibration_status": calibration,
                "brief_audit": brief_audit,
                "brief_work_map": work_map or None,
            }
        )
        print(
            "[live-benchmark] done "
            f"{fixture_name} trial={trial}/{trials}: tokens={total_tokens} "
            f"model_calls={activity['model_calls']} "
            f"tools={activity['tool_executions']} "
            f"worker_rounds={worker_rounds['round_count']} "
            f"worker_round_tokens={worker_rounds['total_tokens']} "
            f"max_worker_round_tokens={worker_rounds['max_round_tokens']} "
            f"band={_token_band_status(total_tokens, band)} calibration={calibration}",
            flush=True,
        )

    summary = summarize_task_benchmark(benchmark_records)
    assert summary["task_count"] == len(fixture_names) * trials
    assert summary["passed"] == len(fixture_names) * trials
    assert summary["failed"] == 0
    print("[live-benchmark] calibration " + json.dumps(summarize_task_calibration(benchmark_records), sort_keys=True), flush=True)
    print("[live-benchmark] brief-audit-summary " + json.dumps(summarize_brief_audits(benchmark_records), sort_keys=True), flush=True)
    _write_live_benchmark_report(benchmark_records)


def _live_benchmark_fixture_names() -> list[str]:
    configured = os.environ.get("ASEC_LIVE_BENCHMARK_TASKS")
    if configured:
        return [name.strip() for name in configured.split(",") if name.strip()]
    names = [
        name
        for name in (path.name for path in FIXTURE_ROOT.iterdir() if path.is_dir())
        if _load_fixture(name).get("benchmark", {}).get("run_by_default", True)
    ]
    return sorted(names, key=lambda name: _load_fixture(name)["benchmark"].get("expected_token_band", {}).get("target", 0))


def _live_benchmark_trials() -> int:
    trials = int(os.environ.get("ASEC_LIVE_BENCHMARK_TRIALS", "1"))
    assert trials > 0, "ASEC_LIVE_BENCHMARK_TRIALS must be positive"
    return trials


def _load_fixture(fixture_name: str) -> dict:
    return json.loads((FIXTURE_ROOT / fixture_name / "task.json").read_text(encoding="utf-8"))


def _token_band_status(total_tokens: int, band: dict | None) -> str:
    if band is None:
        return "not_set"
    if total_tokens < band["min"]:
        return "under"
    if total_tokens > band["max"]:
        return "over"
    return "within"


def _token_calibration_status(total_tokens: int, band: dict | None) -> str:
    """A passing spec run outside its declared range is evidence, not calibration."""
    if band is None:
        return "uncalibrated"
    return "calibrated" if _token_band_status(total_tokens, band) == "within" else "incomplete"


def _assert_acceptance_evidence(fixture: dict, *, fixture_name: str) -> None:
    if not fixture.get("benchmark", {}).get("require_acceptance_evidence"):
        return
    criteria = fixture.get("acceptance_criteria")
    evidence = fixture.get("acceptance_evidence")
    assert isinstance(criteria, list) and criteria, f"{fixture_name}: missing acceptance criteria"
    assert isinstance(evidence, list) and len(evidence) == len(criteria), (
        f"{fixture_name}: every acceptance criterion must have executable evidence"
    )
    assert all(isinstance(references, list) and references for references in evidence), (
        f"{fixture_name}: acceptance evidence cannot be empty"
    )


def _run_independent_brief_audit(*, fixture: dict, target_repo: Path, model: str, timeout_seconds: float) -> dict:
    """Ask a separate read-only model to measure delivery beyond the verifier slice."""
    output_path = target_repo.parent / f"{target_repo.name}_brief_audit.json"
    result = subprocess.run(
        [
            "codex", "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
            "--skip-git-repo-check", "--sandbox", "read-only", "--model", model,
            "--output-last-message", str(output_path), "-",
        ],
        cwd=target_repo,
        input=build_brief_audit_prompt(fixture),
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    try:
        payload = json.loads(output_path.read_text(encoding="utf-8"))
    except (OSError, json.JSONDecodeError) as error:
        raise AssertionError(f"brief auditor did not return valid JSON: {error}") from error
    return normalize_brief_audit(payload, criteria=list(fixture["acceptance_criteria"]))


def _run_brief_work_map(*, fixture: dict, target_repo: Path, model: str, timeout_seconds: float) -> str:
    """Create advisory pre-edit context; it cannot modify the benchmark repository."""
    output_path = target_repo.parent / f"{target_repo.name}_brief_work_map.md"
    prompt = (
        "Inspect this repository read-only before implementation. Create a concise pre-edit delivery map for "
        "the client brief below. Identify the existing modules/interfaces to inspect, the dependency order of "
        "the requested behaviors, cross-cutting invariants, and likely omissions. Do not propose code or tests; "
        "do not modify files. Return Markdown only.\n\n"
        f"Client brief:\n{fixture['task']}\n\nPublished acceptance criteria:\n"
        + "\n".join(f"- {criterion}" for criterion in fixture["acceptance_criteria"])
    )
    result = subprocess.run(
        [
            "codex", "exec", "--ephemeral", "--ignore-user-config", "--ignore-rules",
            "--skip-git-repo-check", "--sandbox", "read-only", "--model", model,
            "--output-last-message", str(output_path), "-",
        ],
        cwd=target_repo,
        input=prompt,
        capture_output=True,
        text=True,
        timeout=timeout_seconds,
        check=False,
    )
    assert result.returncode == 0, result.stdout + result.stderr
    work_map = output_path.read_text(encoding="utf-8").strip()
    assert work_map, "brief work-map model returned no context"
    return work_map


def _write_live_benchmark_report(records: list[dict]) -> None:
    """Optionally retain live evidence after pytest cleans its temporary worktree."""
    configured = os.environ.get("ASEC_LIVE_BENCHMARK_REPORT")
    if not configured:
        return
    report_path = Path(configured)
    report_path.parent.mkdir(parents=True, exist_ok=True)
    report_path.write_text(
        json.dumps(
            {
                "records": records,
                "benchmark": summarize_task_benchmark(records),
                "calibration": summarize_task_calibration(records),
                "brief_audit": summarize_brief_audits(records),
            },
            indent=2,
            sort_keys=True,
        ) + "\n",
        encoding="utf-8",
    )
    print(f"[live-benchmark] report={report_path}", flush=True)


def _live_progress_snapshot(conn, *, project_id: str, projection: dict[str, object]) -> dict[str, object]:
    rows = conn.execute(
        "SELECT token_usage, metadata FROM model_invocation_results WHERE project_id = ?",
        (project_id,),
    ).fetchall()
    tokens = 0
    worker_rounds = 0
    for row in rows:
        try:
            usage = json.loads(row["token_usage"] or "{}")
            metadata = json.loads(row["metadata"] or "{}")
        except (TypeError, json.JSONDecodeError, KeyError, IndexError):
            usage = {}
            metadata = {}
        tokens += int(usage.get("total_tokens", usage.get("prompt_tokens", 0) + usage.get("completion_tokens", 0)) or 0)
        if metadata.get("tool_round") is not None:
            worker_rounds += 1
    tools = conn.execute(
        "SELECT COUNT(*) AS count FROM tool_requests WHERE project_id = ?",
        (project_id,),
    ).fetchone()["count"]
    return {
        "task_status": "succeeded" if projection.get("verification") == "passed" else "incomplete",
        "tokens": tokens,
        "model_calls": len(rows),
        "worker_rounds": worker_rounds,
        "tools": int(tools or 0),
        "team_tasks": "none",
    }


def _live_benchmark_budget_stop_reason(
    progress: dict[str, object],
    previous_progress: dict[str, object] | None,
    *,
    elapsed_seconds: float,
    max_seconds: int,
    max_tokens: int,
    max_tick_tokens: int,
) -> str | None:
    tokens = _live_progress_tokens(progress)
    tick_tokens = _live_progress_tick_tokens(progress, previous_progress)
    if max_seconds > 0 and elapsed_seconds > max_seconds:
        return "elapsed_budget_exhausted"
    if max_tokens > 0 and tokens > max_tokens:
        return "token_budget_exhausted"
    if max_tick_tokens > 0 and tick_tokens > max_tick_tokens:
        return "tick_token_budget_exhausted"
    return None


def _live_progress_tick_tokens(
    progress: dict[str, object],
    previous_progress: dict[str, object] | None,
) -> int:
    previous_tokens = _live_progress_tokens(previous_progress) if previous_progress is not None else 0
    return max(0, _live_progress_tokens(progress) - previous_tokens)


def _live_progress_tokens(progress: dict[str, object] | None) -> int:
    if progress is None:
        return 0
    return int(progress.get("tokens", 0) or 0)


def _copy_live_target_repo(root: Path, fixture_name: str, *, trial: int = 1) -> Path:
    source = FIXTURE_ROOT / fixture_name / "target_repo"
    target = root / f"live_benchmark_{fixture_name}_trial_{trial}_repo"
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    runtime_python = target / ".asec" / "runtime" / ".venv" / "bin" / "python"
    runtime_python.parent.mkdir(parents=True, exist_ok=True)
    runtime_python.write_text(f"#!/bin/sh\nexec {sys.executable!s} \"$@\"\n", encoding="utf-8")
    runtime_python.chmod(0o755)
    _init_git_repo(target)
    return target


def _materialize_verifier_specs(fixture_name: str, target_repo: Path) -> None:
    """Expose held-out checks only after the worker has finished editing."""
    source = FIXTURE_ROOT / fixture_name / "verifier_specs"
    if source.is_dir():
        shutil.copytree(source, target_repo / "specs", dirs_exist_ok=True)


def _init_git_repo(target: Path) -> None:
    commands = [
        ["git", "init"],
        ["git", "config", "user.email", "asec-live-benchmark@example.test"],
        ["git", "config", "user.name", "ASEC Live Benchmark"],
        ["git", "add", "."],
        ["git", "commit", "--allow-empty", "-m", "initial fixture state"],
    ]
    for command in commands:
        subprocess.run(command, cwd=target, text=True, capture_output=True, check=True)


def _expected_owned_artifacts(fixture: dict, produced_files: list[str]) -> bool:
    changed = set(produced_files)
    for owned_path in fixture["owned_paths"]:
        if owned_path in changed or any(path.startswith(f"{owned_path.rstrip('/')}/") for path in changed):
            return True
    return False


def _run_specs(target_repo: Path):
    return subprocess.run(
        [sys.executable, "-m", "pytest", "specs"],
        cwd=target_repo,
        text=True,
        capture_output=True,
        check=False,
    )


def _repo_changed_files(target_repo: Path) -> list[str]:
    completed = subprocess.run(
        ["git", "diff", "--name-only"],
        cwd=target_repo,
        text=True,
        capture_output=True,
        check=False,
    )
    if completed.returncode != 0:
        return []
    return sorted(line.strip() for line in completed.stdout.splitlines() if line.strip())


# End of serial benchmark helpers.
