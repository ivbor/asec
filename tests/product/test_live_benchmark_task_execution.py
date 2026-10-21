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

from asec.benchmarking import get_project_benchmark_snapshot, summarize_task_benchmark
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task, get_task
from asec.control_plane.reviews import apply_worker_run_decision, apply_worker_team_review_decision
from asec.control_plane.unblock import replan_parent
from asec.graph.main import run_main_tick_async
from asec.model_clients.codex_cli import CodexCliClient
from asec.policies import policy_kind
from asec.worker.models import WorkerReviewCreate
from asec.worker.worker_dispatcher import get_sprint_worker_run
from asec.worker.worker_teams import get_worker_team_task, list_worker_team_tasks, list_worker_teams
from asec.worker.worker_reviews import worker_review_for_run
from asec.worker.workers import create_worker_review, get_worker_run, list_worker_runs

from tests.product.test_e2e_task_execution import _copy_worker_prompt


FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "benchmark_tasks"


def run_main_tick(*args, **kwargs):
    return asyncio.run(run_main_tick_async(*args, **kwargs))


def run_main_tick_with_timeout(*args, timeout_seconds: float | None, **kwargs):
    async def _run():
        coroutine = run_main_tick_async(*args, **kwargs)
        if timeout_seconds is None:
            return await coroutine
        return await asyncio.wait_for(coroutine, timeout=timeout_seconds)

    return asyncio.run(_run())


pytestmark = pytest.mark.skipif(
    os.environ.get("ASEC_RUN_LIVE_MODEL_TESTS") != "1",
    reason="set ASEC_RUN_LIVE_MODEL_TESTS=1 to run real Codex CLI benchmark tasks",
)


def test_live_codex_executes_selected_benchmark_task_fixtures(conn, config):
    _copy_worker_prompt(config)
    model = os.environ.get("ASEC_LIVE_E2E_MODEL") or os.environ.get("ASEC_CODEX_MODEL")
    assert model and model.strip(), "set ASEC_LIVE_E2E_MODEL or ASEC_CODEX_MODEL to pin the live benchmark model"
    model = model.strip()
    timeout_seconds = float(os.environ.get("ASEC_LIVE_E2E_TIMEOUT_SECONDS", "1800"))
    first_response_timeout_seconds = float(
        os.environ.get("ASEC_LIVE_MODEL_FIRST_RESPONSE_TIMEOUT_SECONDS", str(timeout_seconds))
    )
    heartbeat_seconds = float(os.environ.get("ASEC_LIVE_MODEL_HEARTBEAT_SECONDS", "30"))
    max_seconds = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_SECONDS", "7200"))
    max_tokens = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_TOKENS", "2000000"))
    max_tick_tokens = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_TICK_TOKENS", "300000"))
    max_stalled_ticks = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_STALLED_TICKS", "25"))
    max_workers = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_WORKERS", "2"))
    max_tool_rounds = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_TOOL_ROUNDS", "12"))
    max_operator_unblocks = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_OPERATOR_UNBLOCKS", "1"))
    fixture_names = _live_benchmark_fixture_names()
    benchmark_records = []

    for fixture_name in fixture_names:
        started = time.perf_counter()
        fixture = _load_fixture(fixture_name)
        print(f"\n[live-benchmark] start {fixture_name}", flush=True)
        target_repo = _copy_live_target_repo(config.root, fixture_name)
        project_id = create_project(
            conn,
            config,
            ProjectCreate(f"Live benchmark: {fixture['title']}", fixture["task"], str(target_repo)),
        )
        task_id = create_task(
            conn,
            config,
            TaskCreate(
                project_id=project_id,
                title=fixture["title"],
                goal=fixture["task"],
                owner_role="software_engineer",
                owned_paths=fixture["owned_paths"],
                acceptance_criteria=fixture["acceptance_criteria"],
                test_expectations=fixture["test_expectations"],
            ),
        )

        task_results = []
        sprint_worker_run_ids = []
        worker_team_id = None
        previous_progress: dict[str, object] | None = None
        stop_reason: str | None = None
        parent_validation_passed = False
        stalled_ticks = 0
        operator_unblocks = 0
        print(
            f"[live-benchmark] config max_seconds={max_seconds} max_tokens={max_tokens} "
            f"max_tick_tokens={max_tick_tokens} max_stalled_ticks={max_stalled_ticks} "
            f"workers={max_workers} tool_rounds={max_tool_rounds} model={model} "
            f"heartbeat_seconds={heartbeat_seconds} operator_unblocks={max_operator_unblocks}",
            flush=True,
        )
        tick_number = 0
        while True:
            tick_number += 1
            elapsed_before_tick = time.perf_counter() - started
            remaining_seconds = _live_benchmark_remaining_seconds(
                elapsed_seconds=elapsed_before_tick,
                max_seconds=max_seconds,
            )
            if remaining_seconds is not None and remaining_seconds <= 0:
                stop_reason = "elapsed_budget_exhausted"
                print(
                    "[live-benchmark] stop "
                    f"tick={tick_number} reason={stop_reason} "
                    f"elapsed_seconds={elapsed_before_tick:.1f}",
                    flush=True,
                )
                break
            try:
                result = run_main_tick_with_timeout(
                    conn,
                    config,
                    project_id=project_id,
                    dispatch_workers=True,
                    max_workers=max_workers,
                    client_factory=lambda: CodexCliClient(
                        model=model,
                        timeout_seconds=timeout_seconds,
                        first_response_timeout_seconds=first_response_timeout_seconds,
                    ),
                    team_lead_client_factory=lambda: CodexCliClient(
                        model=model,
                        timeout_seconds=timeout_seconds,
                        first_response_timeout_seconds=first_response_timeout_seconds,
                    ),
                    isolate_worktrees=False,
                    automatic_team_recovery=False,
                    max_tool_rounds=max_tool_rounds,
                    execute_metadata={
                        "mode": "live_benchmark_task",
                        "fixture": fixture_name,
                        "model": model,
                        "model_timeout_seconds": timeout_seconds,
                        "model_first_response_timeout_seconds": first_response_timeout_seconds,
                        "model_heartbeat_seconds": heartbeat_seconds,
                        **_live_model_tier_metadata(default_model=model),
                    },
                    timeout_seconds=remaining_seconds,
                )
            except TimeoutError:
                elapsed_seconds = time.perf_counter() - started
                stop_reason = "elapsed_budget_exhausted"
                print(
                    "[live-benchmark] stop "
                    f"tick={tick_number} reason={stop_reason} "
                    f"elapsed_seconds={elapsed_seconds:.1f}",
                    flush=True,
                )
                break
            conn.commit()

            if result.dispatch_result is not None:
                assert result.dispatch_result.selected_task_ids in ([task_id], [])
                sprint_worker_run_ids.append(result.dispatch_result.sprint_worker_run_id)
                task_results.extend(result.dispatch_result.task_results)
                for item in result.dispatch_result.task_results:
                    worker_team_id = worker_team_id or item.worker_team_id
            parent_validation_passed = parent_validation_passed or any(
                action.action_type == "parent_validation.reconcile"
                and action.status == "done"
                and action.metadata.get("passed") is True
                for action in result.actions
            )
            progress = _live_progress_snapshot(conn, project_id=project_id, task_id=task_id, worker_team_id=worker_team_id)
            tick_tokens = _live_progress_tick_tokens(progress, previous_progress)
            elapsed_seconds = time.perf_counter() - started
            print(
                "[live-benchmark] tick="
                f"{tick_number} task_status={progress['task_status']} "
                f"tokens={progress['tokens']} tick_tokens={tick_tokens} "
                f"elapsed_seconds={elapsed_seconds:.1f} model_calls={progress['model_calls']} "
                f"worker_rounds={progress['worker_rounds']} tools={progress['tools']} "
                f"team_tasks={progress['team_tasks']}",
                flush=True,
            )
            stalled_ticks = _live_benchmark_stalled_ticks(progress, previous_progress, stalled_ticks)
            stop_reason = _live_benchmark_budget_stop_reason(
                progress,
                previous_progress,
                elapsed_seconds=elapsed_seconds,
                max_seconds=max_seconds,
                max_tokens=max_tokens,
                max_tick_tokens=max_tick_tokens,
            )
            stop_reason = stop_reason or _live_benchmark_terminal_stop_reason(progress)
            stop_reason = stop_reason or _live_benchmark_stall_stop_reason(
                stalled_ticks=stalled_ticks,
                max_stalled_ticks=max_stalled_ticks,
            )
            previous_progress = progress
            if stop_reason is not None:
                if (
                    _operator_unblock_available(
                        stop_reason,
                        worker_team_id=worker_team_id,
                        used=operator_unblocks,
                        limit=max_operator_unblocks,
                    )
                ):
                    operator_unblocks += 1
                    operator_result = replan_parent(conn, config, worker_team_id=worker_team_id, actor="benchmark_operator")
                    conn.commit()
                    progress_after_operator = _live_progress_snapshot(
                        conn,
                        project_id=project_id,
                        task_id=task_id,
                        worker_team_id=worker_team_id,
                    )
                    print(
                        "[live-benchmark] operator_unblock="
                        f"{operator_unblocks} decision={operator_result.get('decision')} "
                        f"recommended={operator_result.get('recommended_action')} "
                        f"applied={operator_result.get('applied')} "
                        f"task_status={progress_after_operator['task_status']} "
                        f"team_tasks={progress_after_operator['team_tasks']}",
                        flush=True,
                    )
                    if progress_after_operator["task_status"] != "blocked":
                        stop_reason = None
                        stalled_ticks = 0
                        previous_progress = progress_after_operator
                        continue
                print(
                    "[live-benchmark] stop "
                    f"tick={tick_number} reason={stop_reason} "
                    f"tokens={progress['tokens']} tick_tokens={tick_tokens} "
                    f"elapsed_seconds={elapsed_seconds:.1f} stalled_ticks={stalled_ticks}",
                    flush=True,
                )
                break
            if get_task(conn, task_id)["status"] == "needs_review":
                completed = _run_specs(target_repo)
                if completed.returncode == 0:
                    break
                if worker_team_id is not None:
                    asyncio.run(
                        apply_worker_team_review_decision(
                            conn,
                            config,
                            worker_team_id=worker_team_id,
                            actor="operator",
                        )
                    )
                    conn.commit()
                    continue
                break

        assert stop_reason is None, {
            "stop_reason": stop_reason,
            "diagnostics": _task_timeout_diagnostics(conn, task_id),
        }
        assert task_results, "live benchmark graph ticks did not produce worker task results"
        assert get_task(conn, task_id)["status"] == "needs_review", _task_timeout_diagnostics(conn, task_id)
        assert parent_validation_passed or any(_worker_team_task_validation_scope(conn, item) == "parent" for item in task_results)

        changed_files = sorted({path for item in task_results for path in item.changed_files})
        repo_changed_files = _repo_changed_files(target_repo)
        produced_files = sorted(set(changed_files) | set(repo_changed_files))
        assert not any(path == "specs" or path.startswith("specs/") for path in produced_files), produced_files
        assert _expected_owned_artifacts(fixture, produced_files)

        completed = _run_specs(target_repo)
        assert completed.returncode == 0, completed.stdout + completed.stderr

        if worker_team_id is not None:
            asyncio.run(
                apply_worker_team_review_decision(
                    conn,
                    config,
                    worker_team_id=worker_team_id,
                    decision="accept",
                    actor="operator",
                )
            )
        accepted_worker_run_ids = _accept_reviewable_worker_runs(conn, config, task_id, task_results)
        conn.commit()

        worker_runs = [get_worker_run(conn, worker_run_id) for worker_run_id in sorted(accepted_worker_run_ids)]
        sprint_runs = [get_sprint_worker_run(conn, sprint_id) for sprint_id in sprint_worker_run_ids if sprint_id is not None]
        persisted = get_project_benchmark_snapshot(conn, config, project_id=project_id)
        band = fixture["benchmark"]["expected_token_band"]

        assert sprint_runs and all(run["status"] == "completed" for run in sprint_runs)
        assert worker_runs and all(run["status"] == "accepted" for run in worker_runs)
        assert persisted["accepted_changes"]["model_calls"] >= 1
        activity = persisted["project_activity"]
        worker_rounds = activity["worker_rounds"]
        total_tokens = activity["total_tokens"]
        assert total_tokens > 0

        benchmark_records.append(
            {
                "fixture_id": fixture["id"],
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
            }
        )
        print(
            "[live-benchmark] done "
            f"{fixture_name}: tokens={total_tokens} "
            f"model_calls={activity['model_calls']} "
            f"tools={activity['tool_executions']} "
            f"worker_rounds={worker_rounds['round_count']} "
            f"worker_round_tokens={worker_rounds['total_tokens']} "
            f"max_worker_round_tokens={worker_rounds['max_round_tokens']} "
            f"band={_token_band_status(total_tokens, band)}",
            flush=True,
        )

    summary = summarize_task_benchmark(benchmark_records)
    assert summary["task_count"] == len(fixture_names)
    assert summary["passed"] == len(fixture_names)
    assert summary["failed"] == 0


def _live_benchmark_fixture_names() -> list[str]:
    configured = os.environ.get("ASEC_LIVE_BENCHMARK_TASKS")
    if configured:
        return [name.strip() for name in configured.split(",") if name.strip()]
    names = [
        name
        for name in (path.name for path in FIXTURE_ROOT.iterdir() if path.is_dir())
        if _load_fixture(name).get("benchmark", {}).get("run_by_default", True)
    ]
    return sorted(names, key=lambda name: _load_fixture(name)["benchmark"]["expected_token_band"]["target"])


def _live_model_tier_metadata(*, default_model: str) -> dict[str, str]:
    return {
        "model_fast": (os.environ.get("ASEC_MODEL_FAST") or default_model).strip(),
        "model_balanced": (os.environ.get("ASEC_MODEL_BALANCED") or default_model).strip(),
        "model_deep": (os.environ.get("ASEC_MODEL_DEEP") or default_model).strip(),
    }


def _load_fixture(fixture_name: str) -> dict:
    return json.loads((FIXTURE_ROOT / fixture_name / "task.json").read_text(encoding="utf-8"))


def _token_band_status(total_tokens: int, band: dict) -> str:
    if total_tokens < band["min"]:
        return "under"
    if total_tokens > band["max"]:
        return "over"
    return "within"


def _live_progress_snapshot(conn, *, project_id: str, task_id: str, worker_team_id: str | None) -> dict[str, object]:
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
    team_task_counts: dict[str, int] = {}
    if worker_team_id is not None:
        for team_task in list_worker_team_tasks(conn, worker_team_id):
            status = str(team_task["status"])
            team_task_counts[status] = team_task_counts.get(status, 0) + 1
    return {
        "task_status": get_task(conn, task_id)["status"],
        "tokens": tokens,
        "model_calls": len(rows),
        "worker_rounds": worker_rounds,
        "tools": int(tools or 0),
        "team_tasks": ",".join(f"{status}:{count}" for status, count in sorted(team_task_counts.items())) or "none",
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


def _live_benchmark_terminal_stop_reason(progress: dict[str, object]) -> str | None:
    if progress.get("task_status") == "blocked":
        return "task_blocked"
    return None


def _operator_unblock_available(
    stop_reason: str | None,
    *,
    worker_team_id: str | None,
    used: int,
    limit: int,
) -> bool:
    return stop_reason == "task_blocked" and worker_team_id is not None and used < limit


def _live_benchmark_remaining_seconds(*, elapsed_seconds: float, max_seconds: int) -> float | None:
    if max_seconds <= 0:
        return None
    return max_seconds - elapsed_seconds


def _live_benchmark_stalled_ticks(
    progress: dict[str, object],
    previous_progress: dict[str, object] | None,
    stalled_ticks: int,
) -> int:
    if previous_progress is None:
        return 0
    if _live_progress_signature(progress) == _live_progress_signature(previous_progress):
        return stalled_ticks + 1
    return 0


def _live_benchmark_stall_stop_reason(*, stalled_ticks: int, max_stalled_ticks: int) -> str | None:
    if max_stalled_ticks > 0 and stalled_ticks >= max_stalled_ticks:
        return "no_progress_stall"
    return None


def _live_progress_signature(progress: dict[str, object]) -> tuple[object, ...]:
    return (
        progress.get("task_status"),
        progress.get("tokens"),
        progress.get("model_calls"),
        progress.get("worker_rounds"),
        progress.get("tools"),
        progress.get("team_tasks"),
    )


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


def _task_timeout_diagnostics(conn, task_id: str) -> dict[str, object]:
    task = get_task(conn, task_id)
    teams = list_worker_teams(conn, task_id=task_id)
    return {
        "task_status": task["status"],
        "worker_teams": [
            {
                "id": team["id"],
                "status": team["status"],
                "metadata_keys": sorted(team["metadata"].keys()),
                "terminal_escalation": team["metadata"].get("terminal_escalation"),
                "contract_repair_escalation": team["metadata"].get("contract_repair_escalation"),
                "tasks": [
                    {
                        "id": team_task["id"],
                        "title": team_task["title"],
                        "status": team_task["status"],
                        "worker_subloop_id": team_task["worker_subloop_id"],
                        "blocker": team_task["blocker"],
                        "escalation": (
                            team_task["metadata"].get("escalation")
                            if isinstance(team_task.get("metadata"), dict)
                            else None
                        ),
                    }
                    for team_task in list_worker_team_tasks(conn, team["id"])
                ],
            }
            for team in teams
        ],
    }


def _copy_live_target_repo(root: Path, fixture_name: str) -> Path:
    source = FIXTURE_ROOT / fixture_name / "target_repo"
    target = root / f"live_benchmark_{fixture_name}_repo"
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    runtime_python = target / ".asec" / "runtime" / ".venv" / "bin" / "python"
    runtime_python.parent.mkdir(parents=True, exist_ok=True)
    runtime_python.write_text(f"#!/bin/sh\nexec {sys.executable!s} \"$@\"\n", encoding="utf-8")
    runtime_python.chmod(0o755)
    _init_git_repo(target)
    return target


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


def _worker_team_task_validation_scope(conn, task_result) -> str:
    if task_result.worker_team_task_id is None:
        return "parent"
    return str(get_worker_team_task(conn, task_result.worker_team_task_id)["metadata"].get("validation_scope") or "slice")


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


def _accept_reviewable_worker_runs(conn, config, task_id: str, task_results: list) -> set[str]:
    task_worker_run_ids = {
        str(item.worker_run_id)
        for item in task_results
        if item.worker_run_id is not None
    }
    task_worker_run_ids.update(
        str(run["id"])
        for run in list_worker_runs(conn, task_id=task_id)
        if run["status"] in {"submitted_for_review", "reviewed", "accepted"}
    )

    accepted_worker_run_ids = set()
    for worker_run_id in sorted(task_worker_run_ids):
        worker_run = get_worker_run(conn, worker_run_id)
        if worker_run["status"] == "submitted_for_review":
            create_worker_review(
                conn,
                config,
                WorkerReviewCreate(
                    worker_run_id=worker_run_id,
                    verdict="approve",
                    findings=["live benchmark fixture output passed repository specs"],
                    tests_reviewed=["python -m pytest specs"],
                ),
            )
        worker_run = get_worker_run(conn, worker_run_id)
        review = worker_review_for_run(conn, worker_run_id)
        can_accept = review is not None and policy_kind(review.get("policy_outcome")) == "accept"
        if worker_run["status"] == "accepted":
            accepted_worker_run_ids.add(worker_run_id)
        elif worker_run["status"] == "reviewed" and can_accept:
            apply_worker_run_decision(
                conn,
                config,
                worker_run_id=worker_run_id,
                decision="accept",
                reason="live benchmark fixture passed repository specs",
                actor="operator",
            )
            accepted_worker_run_ids.add(worker_run_id)
    return accepted_worker_run_ids
