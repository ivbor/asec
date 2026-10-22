from __future__ import annotations

import asyncio
import json
import os
import shutil
import subprocess
import sys
import time

import pytest

from asec.benchmarking import get_project_benchmark_snapshot, summarize_task_benchmark
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task, get_task
from asec.control_plane.reviews import apply_worker_run_decision, apply_worker_team_review_decision
from asec.control_plane.scope_escalations import decide_scope_expansion, request_scope_expansion
from asec.control_plane.unblock import pivot_worker_team_slice
from asec.graph.main import run_main_tick_async
from asec.model_clients.codex_cli import CodexCliClient
from asec.planning.parent_task_split import descendant_tasks_for_parent_split
from asec.policies import policy_kind
from asec.worker.models import WorkerReviewCreate
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_dispatcher import get_sprint_worker_run
from asec.worker.worker_teams import get_worker_team_task, list_worker_team_tasks, list_worker_teams
from asec.worker.worker_reviews import worker_review_for_run
from asec.worker.workers import create_worker_review, get_worker_run, list_worker_runs

from tests.product.test_e2e_task_execution import (
    _copy_worker_prompt,
    _expected_changed_files,
    FIXTURE_ROOT,
    _load_fixture,
)


def run_main_tick(*args, **kwargs):
    return asyncio.run(run_main_tick_async(*args, **kwargs))


pytestmark = pytest.mark.skipif(
    os.environ.get("ASEC_RUN_LIVE_MODEL_TESTS") != "1",
    reason="set ASEC_RUN_LIVE_MODEL_TESTS=1 to run real Codex CLI product E2E benchmarks",
)


def test_live_codex_executes_e2e_task_fixtures_and_records_benchmarks(conn, config):
    _copy_worker_prompt(config)
    model = os.environ.get("ASEC_LIVE_E2E_MODEL") or os.environ.get("ASEC_CODEX_MODEL")
    assert model and model.strip(), "set ASEC_LIVE_E2E_MODEL or ASEC_CODEX_MODEL to pin the live E2E model"
    model = model.strip()
    timeout_seconds = float(os.environ.get("ASEC_LIVE_E2E_TIMEOUT_SECONDS", "900"))
    first_response_timeout_seconds = float(
        os.environ.get("ASEC_LIVE_MODEL_FIRST_RESPONSE_TIMEOUT_SECONDS", str(timeout_seconds))
    )
    heartbeat_seconds = float(os.environ.get("ASEC_LIVE_MODEL_HEARTBEAT_SECONDS", "30"))
    max_ticks = int(os.environ.get("ASEC_LIVE_E2E_MAX_TICKS", "16"))
    max_workers = int(os.environ.get("ASEC_LIVE_E2E_MAX_WORKERS", "2"))
    max_tool_rounds = int(os.environ.get("ASEC_LIVE_E2E_MAX_TOOL_ROUNDS", "5"))
    max_operator_pivots = int(os.environ.get("ASEC_LIVE_E2E_MAX_OPERATOR_PIVOTS", "1"))
    require_pivot = os.environ.get("ASEC_LIVE_E2E_REQUIRE_PIVOT") == "1"
    fixture_names = _live_fixture_names()
    benchmark_records = []

    for fixture_name in fixture_names:
        started = time.perf_counter()
        fixture = _load_fixture(fixture_name)
        target_repo = _copy_live_target_repo(config.root, fixture_name)
        project_id = create_project(
            conn,
            config,
            ProjectCreate(f"Live: {fixture['title']}", fixture["task"], str(target_repo)),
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
        operator_pivots = 0
        remaining_ticks = max_ticks
        # A bounded operator pivot is an external state transition, not a
        # worker-execution tick. It grants its follow-up tick when it occurs,
        # including when the block is discovered on the final normal tick.
        while remaining_ticks > 0:
            remaining_ticks -= 1
            result = run_main_tick(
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
                    "mode": "live_product_e2e_benchmark",
                    "fixture": fixture_name,
                    "model": model,
                    "model_timeout_seconds": timeout_seconds,
                    "model_first_response_timeout_seconds": first_response_timeout_seconds,
                    "model_heartbeat_seconds": heartbeat_seconds,
                    **_live_model_tier_metadata(default_model=model),
                },
            )
            conn.commit()

            if result.dispatch_result is not None:
                selectable_task_ids = {task_id}
                if fixture_name == "parent_worker_decomposition":
                    selectable_task_ids.update(
                        str(child["id"]) for child in descendant_tasks_for_parent_split(conn, task_id)
                    )
                assert set(result.dispatch_result.selected_task_ids).issubset(selectable_task_ids)
                sprint_worker_run_ids.append(result.dispatch_result.sprint_worker_run_id)
                task_results.extend(result.dispatch_result.task_results)
                for item in result.dispatch_result.task_results:
                    worker_team_id = worker_team_id or item.worker_team_id
            if (
                get_task(conn, task_id)["status"] == "blocked"
                and worker_team_id is not None
                and operator_pivots < max_operator_pivots
            ):
                pivoted = _pivot_first_blocked_slice(conn, config, worker_team_id)
                assert pivoted is not None, _task_timeout_diagnostics(conn, task_id)
                operator_pivots += 1
                conn.commit()
                remaining_ticks += 1
                continue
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

        assert task_results, "live graph ticks did not produce worker task results"
        if require_pivot:
            assert operator_pivots > 0, "live run completed without exercising pivot_slice"
        if fixture_name == "parent_worker_decomposition":
            assert get_task(conn, task_id)["status"] == "needs_review", _task_timeout_diagnostics(conn, task_id)
        else:
            assert get_task(conn, task_id)["status"] == "needs_review", _task_timeout_diagnostics(conn, task_id)
        if fixture_name == "parent_worker_decomposition":
            _assert_model_parent_worker_decomposition(conn, task_id)
        has_parent_validation = any(_worker_team_task_validation_scope(conn, item) == "parent" for item in task_results)
        has_successful_parent_validation = any(
            _worker_team_task_validation_scope(conn, item) == "parent"
            and item.worker_subloop_status == "succeeded"
            for item in task_results
        )
        for task_result in task_results:
            if task_result.worker_subloop_status != "succeeded":
                assert has_successful_parent_validation, task_result.__dict__
                continue
            if task_result.failures:
                assert has_parent_validation
                assert _worker_team_task_validation_scope(conn, task_result) == "deferred_parent"
        changed_files = sorted({path for item in task_results for path in item.changed_files})
        repo_changed_files = _repo_changed_files(target_repo)
        produced_files = sorted(set(changed_files) | set(repo_changed_files))
        assert not any(path == "specs" or path.startswith("specs/") for path in produced_files), produced_files
        _assert_expected_live_artifacts(fixture["id"], produced_files, target_repo)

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
                        findings=["live model fixture output passed repository specs"],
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
                    reason="live product E2E benchmark passed repository specs",
                    actor="operator",
                )
                accepted_worker_run_ids.add(worker_run_id)
        conn.commit()

        worker_runs = [get_worker_run(conn, worker_run_id) for worker_run_id in sorted(accepted_worker_run_ids)]
        sprint_runs = [get_sprint_worker_run(conn, sprint_id) for sprint_id in sprint_worker_run_ids if sprint_id is not None]
        persisted = get_project_benchmark_snapshot(conn, config, project_id=project_id)
        assert sprint_runs and all(run["status"] == "completed" for run in sprint_runs)
        assert worker_runs and all(run["status"] == "accepted" for run in worker_runs)
        assert get_task(conn, task_id)["status"] == "needs_review"
        assert persisted["worker_runs"]["by_status"]["accepted"] == len(worker_runs)
        assert persisted["accepted_changes"]["accepted_runs"] == len(worker_runs)
        assert persisted["accepted_changes"]["code_changes"] >= 1
        assert persisted["accepted_changes"]["model_calls"] >= 1
        assert persisted["accepted_changes"]["tool_executions"] >= 1
        worker_rounds = persisted["project_activity"]["worker_rounds"]

        benchmark_records.append(
            {
                "fixture_id": fixture["id"],
                "kind": fixture["kind"],
                "passed": True,
                "duration_ms": round((time.perf_counter() - started) * 1000),
                "model_invocations": sum(len(item.model_invocation_ids) for item in task_results),
                "tool_requests": sum(len(run["tool_request_ids"]) for run in worker_runs),
                "changed_files": produced_files,
                "worker_round_count": worker_rounds["round_count"],
                "worker_round_tokens": worker_rounds["total_tokens"],
                "max_worker_round_tokens": worker_rounds["max_round_tokens"],
            }
        )

    summary = summarize_task_benchmark(benchmark_records)
    assert summary["task_count"] == len(fixture_names)
    assert summary["passed"] == len(fixture_names)
    assert summary["failed"] == 0
    assert summary["pass_rate"] == 1.0


def _live_fixture_names() -> list[str]:
    configured = os.environ.get("ASEC_LIVE_E2E_TASKS")
    if not configured:
        return ["simple_bug", "substantial_upgrade", "greenfield_from_scratch"]
    return [name.strip() for name in configured.split(",") if name.strip()]


def _pivot_first_blocked_slice(conn, config, worker_team_id: str) -> dict[str, object] | None:
    """Turn the first concrete terminal slice failure into a targeted live pivot."""
    blocked = next(
        (
            task
            for task in list_worker_team_tasks(conn, worker_team_id)
            if task["status"] in {"blocked", "failed"}
        ),
        None,
    )
    if blocked is None:
        return None
    blocker = str(blocked.get("blocker") or "the previous contract did not produce an executable repair")
    parent_paths = json.loads(get_task(conn, str(blocked["task_id"]))["owned_paths"])
    additional_paths = [path for path in parent_paths if path not in blocked["owned_paths"]]
    if additional_paths:
        request_scope_expansion(
            conn,
            config,
            worker_team_id=worker_team_id,
            worker_team_task_id=str(blocked["id"]),
            paths=additional_paths,
            evidence=[blocker],
            actor="live_operator",
        )
        decide_scope_expansion(conn, config, worker_team_id=worker_team_id, decision="approve", actor="live_operator")
    return pivot_worker_team_slice(
        conn,
        config,
        worker_team_id=worker_team_id,
        worker_team_task_id=str(blocked["id"]),
        replacement=WorkerTeamTaskSpec(
            title=f"{blocked['title']} targeted pivot",
            goal=(
                "Replace the failed slice with a concrete implementation repair. Inspect the existing repository, "
                "make the smallest necessary code change, run focused validation, and report actual changed files. "
                f"Previous blocker: {blocker}"
            ),
            owned_paths=[*blocked["owned_paths"], *additional_paths],
            acceptance_criteria=list(blocked["acceptance_criteria"]),
            test_expectations=list(blocked["test_expectations"]),
            dependencies=list(blocked["dependencies"]),
            assigned_role=str(blocked["assigned_role"]),
            metadata={
                **dict(blocked.get("metadata") or {}),
                "task_intent": {
                    "task_kind": "implementation",
                    "deliverable_types": ["code_change"],
                    "requires_code_change": True,
                    "allows_no_change": False,
                },
            },
        ),
        reason=blocker,
        actor="live_operator",
    )


def _assert_model_parent_worker_decomposition(conn, task_id: str) -> None:
    children = descendant_tasks_for_parent_split(conn, task_id)
    if children:
        assert len(children) >= 2, children
        child_ids = {str(child["id"]) for child in children}
        assert any(
            any(dependency in child_ids for dependency in json.loads(child["dependencies"]))
            for child in children
        ), children
        teams = [team for child in children for team in list_worker_teams(conn, task_id=str(child["id"]))]
    else:
        plan = conn.execute(
            "SELECT id FROM engineering_team_plans WHERE task_id = ? ORDER BY created_at DESC LIMIT 1",
            (task_id,),
        ).fetchone()
        assert plan is not None, "expected either recursive child tasks or a model package plan"
        packages = conn.execute(
            "SELECT title, dependencies, worker_team_id FROM engineering_team_plan_packages "
            "WHERE engineering_team_plan_id = ? ORDER BY sequence",
            (plan["id"],),
        ).fetchall()
        assert len(packages) >= 2, packages
        package_titles = {str(package["title"]) for package in packages}
        assert any(
            any(dependency in package_titles for dependency in json.loads(package["dependencies"]))
            for package in packages
        ), packages
        teams = [
            team
            for package in packages
            if package["worker_team_id"] is not None
            for team in list_worker_teams(conn, task_id=task_id)
            if str(team["id"]) == str(package["worker_team_id"])
        ]
    assert teams, teams
    assert all(
        team["metadata"].get("decomposition_source") == "model_package"
        for team in teams
    ), teams


def _worker_team_task_validation_scope(conn, task_result) -> str:
    if task_result.worker_team_task_id is None:
        return "parent"
    return str(get_worker_team_task(conn, task_result.worker_team_task_id)["metadata"].get("validation_scope") or "slice")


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
                "tasks": [
                    {
                        "id": team_task["id"],
                        "title": team_task["title"],
                        "status": team_task["status"],
                        "worker_subloop_id": team_task["worker_subloop_id"],
                        "blocker": team_task["blocker"],
                    }
                    for team_task in list_worker_team_tasks(conn, team["id"])
                ],
            }
            for team in teams
        ],
    }


def _assert_expected_live_artifacts(fixture_id: str, changed_files: list[str], target_repo) -> None:
    changed = set(changed_files)
    if fixture_id != "greenfield_expense_splitter":
        assert set(_expected_changed_files(fixture_id)).issubset(changed_files)
        return
    assert "README.md" in changed
    assert "expense_splitter/__init__.py" in changed
    assert "expense_splitter/__main__.py" in changed
    assert "expense_splitter/core.py" in changed
    init_path = target_repo / "expense_splitter" / "__init__.py"
    assert init_path.exists()
    assert len(init_path.read_text(encoding="utf-8").splitlines()) <= 30


def _run_specs(target_repo):
    return subprocess.run(
        [sys.executable, "-m", "pytest", "specs"],
        cwd=target_repo,
        text=True,
        capture_output=True,
        check=False,
    )


def _live_model_tier_metadata(*, default_model: str) -> dict[str, str]:
    return {
        "model_fast": (os.environ.get("ASEC_MODEL_FAST") or default_model).strip(),
        "model_balanced": (os.environ.get("ASEC_MODEL_BALANCED") or default_model).strip(),
        "model_deep": (os.environ.get("ASEC_MODEL_DEEP") or default_model).strip(),
    }


def _repo_changed_files(target_repo) -> list[str]:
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


def _copy_live_target_repo(root, fixture_name: str):
    source = FIXTURE_ROOT / fixture_name / "target_repo"
    target = root / f"live_{fixture_name}_repo"
    shutil.copytree(source, target, ignore=shutil.ignore_patterns("__pycache__", ".pytest_cache"))
    runtime_python = target / ".asec" / "runtime" / ".venv" / "bin" / "python"
    runtime_python.parent.mkdir(parents=True, exist_ok=True)
    runtime_python.write_text(f"#!/bin/sh\nexec {sys.executable!s} \"$@\"\n", encoding="utf-8")
    runtime_python.chmod(0o755)
    _init_git_repo(target)
    return target


def _init_git_repo(target) -> None:
    commands = [
        ["git", "init"],
        ["git", "config", "user.email", "asec-live-benchmark@example.test"],
        ["git", "config", "user.name", "ASEC Live Benchmark"],
        ["git", "add", "."],
        ["git", "commit", "--allow-empty", "-m", "initial fixture state"],
    ]
    for command in commands:
        subprocess.run(command, cwd=target, text=True, capture_output=True, check=True)
