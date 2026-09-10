from __future__ import annotations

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
from asec.graph.main import run_main_tick
from asec.model_clients.codex_cli import CodexCliClient
from asec.policies import policy_kind
from asec.worker.models import WorkerReviewCreate
from asec.worker.worker_dispatcher import get_sprint_worker_run
from asec.worker.worker_teams import get_worker_team_task
from asec.worker.worker_reviews import worker_review_for_run
from asec.worker.workers import create_worker_review, get_worker_run, list_worker_runs

from tests.product.test_e2e_task_execution import _copy_worker_prompt


FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "benchmark_tasks"

pytestmark = pytest.mark.skipif(
    os.environ.get("ASEC_RUN_LIVE_MODEL_TESTS") != "1",
    reason="set ASEC_RUN_LIVE_MODEL_TESTS=1 to run real Codex CLI benchmark tasks",
)


def test_live_codex_executes_selected_benchmark_task_fixtures(conn, config):
    _copy_worker_prompt(config)
    model = os.environ.get("ASEC_LIVE_E2E_MODEL") or os.environ.get("ASEC_CODEX_MODEL")
    timeout_seconds = float(os.environ.get("ASEC_LIVE_E2E_TIMEOUT_SECONDS", "1800"))
    max_ticks = int(os.environ.get("ASEC_LIVE_BENCHMARK_MAX_TICKS", "24"))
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
        for _tick in range(max_ticks):
            result = run_main_tick(
                conn,
                config,
                project_id=project_id,
                dispatch_workers=True,
                client_factory=lambda: CodexCliClient(
                    model=model,
                    timeout_seconds=timeout_seconds,
                ),
                team_lead_client_factory=lambda: CodexCliClient(
                    model=model,
                    timeout_seconds=timeout_seconds,
                ),
                isolate_worktrees=False,
                max_tool_rounds=10,
                execute_metadata={
                    "mode": "live_benchmark_task",
                    "fixture": fixture_name,
                    "model": model,
                    "model_timeout_seconds": timeout_seconds,
                },
            )
            conn.commit()

            if result.dispatch_result is not None:
                assert result.dispatch_result.selected_task_ids in ([task_id], [])
                sprint_worker_run_ids.append(result.dispatch_result.sprint_worker_run_id)
                task_results.extend(result.dispatch_result.task_results)
                for item in result.dispatch_result.task_results:
                    worker_team_id = worker_team_id or item.worker_team_id
            if get_task(conn, task_id)["status"] == "needs_review":
                completed = _run_specs(target_repo)
                if completed.returncode == 0:
                    break
                if worker_team_id is not None:
                    apply_worker_team_review_decision(
                        conn,
                        config,
                        worker_team_id=worker_team_id,
                        actor="operator",
                    )
                    conn.commit()
                    continue
                break

        assert task_results, "live benchmark graph ticks did not produce worker task results"
        assert get_task(conn, task_id)["status"] == "needs_review"
        assert any(_worker_team_task_validation_scope(conn, item) == "parent" for item in task_results)

        changed_files = sorted({path for item in task_results for path in item.changed_files})
        repo_changed_files = _repo_changed_files(target_repo)
        produced_files = sorted(set(changed_files) | set(repo_changed_files))
        assert not any(path == "specs" or path.startswith("specs/") for path in produced_files), produced_files
        assert _expected_owned_artifacts(fixture, produced_files)

        completed = _run_specs(target_repo)
        assert completed.returncode == 0, completed.stdout + completed.stderr

        if worker_team_id is not None:
            apply_worker_team_review_decision(
                conn,
                config,
                worker_team_id=worker_team_id,
                decision="accept",
                actor="operator",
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
        total_tokens = persisted["project_activity"]["total_tokens"]
        assert total_tokens > 0

        benchmark_records.append(
            {
                "fixture_id": fixture["id"],
                "kind": fixture["kind"],
                "passed": True,
                "duration_ms": round((time.perf_counter() - started) * 1000),
                "model_invocations": persisted["project_activity"]["model_calls"],
                "tool_requests": persisted["project_activity"]["tool_executions"],
                "changed_files": produced_files,
                "tokens": total_tokens,
                "expected_token_band": band,
                "token_band_status": _token_band_status(total_tokens, band),
            }
        )
        print(
            "[live-benchmark] done "
            f"{fixture_name}: tokens={total_tokens} "
            f"model_calls={persisted['project_activity']['model_calls']} "
            f"tools={persisted['project_activity']['tool_executions']} "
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


def _load_fixture(fixture_name: str) -> dict:
    return json.loads((FIXTURE_ROOT / fixture_name / "task.json").read_text(encoding="utf-8"))


def _token_band_status(total_tokens: int, band: dict) -> str:
    if total_tokens < band["min"]:
        return "under"
    if total_tokens > band["max"]:
        return "over"
    return "within"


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
