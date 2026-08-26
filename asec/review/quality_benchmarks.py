from __future__ import annotations

from asec.storage.types import DatabaseConnection

import json
import sqlite3
import uuid
from pathlib import Path
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
from asec.control.storage.repositories.projects import get_project
from .storage.repositories import review_controls as review_repo


REGRESSION_COVERAGE_COMMAND = [
    ".venv/bin/python",
    "-m",
    "pytest",
    "--cov=asec",
    "--cov-report=term-missing:skip-covered",
    "-q",
]
MINIMUM_ASEC_COVERAGE_PERCENT = 88
REGRESSION_COVERAGE_TIMEOUT_SECONDS = 120
EXTERNAL_REPO_BENCHMARK_STATUS = "repo_specific_command_required"


def default_repo_regression_benchmarks() -> dict[str, Any]:
    return {
        "code_change_policy": "If a worker changes Python code, it must run the repo regression coverage benchmark.",
        "code_path_globs": ["*.py"],
        "coverage": {
            "command": REGRESSION_COVERAGE_COMMAND,
            "timeout_seconds": REGRESSION_COVERAGE_TIMEOUT_SECONDS,
            "minimum_percent": MINIMUM_ASEC_COVERAGE_PERCENT,
            "measured_package": "asec",
            "prompts_excluded": True,
        },
    }


def external_repo_regression_benchmarks() -> dict[str, Any]:
    return {
        "code_change_policy": (
            "No default repo-wide coverage command is defined for this repository. "
            "Workers must use task test_expectations or discovered repo-specific commands. "
            "If no reliable command exists, treat adding scoped repo verification or coverage tooling as part of "
            "the implementation work when it fits the task scope; request allowlist approval before running the "
            "new command. Escalate only when the needed verification command or dependency requires operator "
            "approval or exceeds the task boundary."
        ),
        "code_path_globs": ["*.py"],
        "coverage": {
            "command": [],
            "timeout_seconds": None,
            "minimum_percent": None,
            "measured_package": None,
            "prompts_excluded": False,
            "status": EXTERNAL_REPO_BENCHMARK_STATUS,
            "reason": (
                "Project repo_path is outside the ASEC application repository; repo-native verification or "
                "coverage tooling may need to be discovered or implemented before changed code can be accepted."
            ),
        },
    }


def define_initial_project_quality_benchmarks(
    conn: DatabaseConnection,
    config: Config,
    *,
    project_id: str,
    repo_path: str | None = None,
    actor: str = "engineering_lead",
) -> str:
    existing_id = review_repo.get_project_quality_benchmark_id(
        conn,
        project_id=project_id,
        name="repo_regression_coverage",
    )
    if existing_id is not None:
        return existing_id
    benchmark_id = str(uuid.uuid4())
    timestamp = now()
    benchmark_policy = (
        default_repo_regression_benchmarks()
        if _repo_uses_asec_default_benchmark(config, repo_path)
        else external_repo_regression_benchmarks()
    )
    benchmark = benchmark_policy["coverage"]
    review_repo.insert_project_quality_benchmark(
        conn,
        benchmark_id=benchmark_id,
        project_id=project_id,
        name="repo_regression_coverage",
        benchmark_type="coverage",
        command_json=json.dumps(benchmark["command"]),
        minimum_percent=benchmark["minimum_percent"],
        measured_package=benchmark["measured_package"],
        prompts_excluded=benchmark["prompts_excluded"],
        lifecycle="initial_scaffolding",
        created_by=actor,
        metadata_json=json.dumps(
            {
                "defined_by_node": "engineering_lead",
                "scope": "python_code_changes",
                "timeout_seconds": benchmark["timeout_seconds"],
                "status": benchmark.get("status", "available"),
                "reason": benchmark.get("reason"),
            },
            sort_keys=True,
        ),
        created_at=timestamp,
    )
    record_event(
        conn,
        config,
        actor=actor,
        event_type="quality_benchmark.defined",
        target_type="project",
        target_id=project_id,
        metadata={"benchmark_id": benchmark_id, "name": "repo_regression_coverage"},
    )
    return benchmark_id


def get_project_regression_benchmarks(
    conn: DatabaseConnection,
    project_id: str,
    *,
    config: Config | None = None,
) -> dict[str, Any]:
    row = review_repo.get_project_quality_benchmark(conn, project_id=project_id, name="repo_regression_coverage")
    project = get_project(conn, project_id)
    if project is not None and not _repo_uses_asec_default_benchmark_for_project(project["repo_path"], config):
        benchmark = external_repo_regression_benchmarks()
        benchmark["source"] = "project_quality_benchmarks" if row is not None else "default_fallback"
        if row is not None:
            benchmark["coverage"]["benchmark_id"] = row["id"]
            benchmark["coverage"]["created_by"] = row["created_by"]
            benchmark["coverage"]["lifecycle"] = row["lifecycle"]
        return benchmark
    if row is None:
        benchmark = (
            default_repo_regression_benchmarks()
            if project is None or _repo_uses_asec_default_benchmark_for_project(project["repo_path"], config)
            else external_repo_regression_benchmarks()
        )
        benchmark["source"] = "default_fallback"
        return benchmark
    metadata = json.loads(row["metadata"] or "{}")
    timeout_seconds = metadata.get("timeout_seconds", REGRESSION_COVERAGE_TIMEOUT_SECONDS)
    status = metadata.get("status", "available")
    return {
        "code_change_policy": (
            "If a worker changes Python code, it must run the repo regression coverage benchmark."
            if status == "available"
            else external_repo_regression_benchmarks()["code_change_policy"]
        ),
        "code_path_globs": ["*.py"],
        "coverage": {
            "benchmark_id": row["id"],
            "command": json.loads(row["command"]),
            "timeout_seconds": timeout_seconds,
            "minimum_percent": row["minimum_percent"],
            "measured_package": row["measured_package"],
            "prompts_excluded": bool(row["prompts_excluded"]),
            "created_by": row["created_by"],
            "lifecycle": row["lifecycle"],
            "status": status,
            "reason": metadata.get("reason"),
        },
        "source": "project_quality_benchmarks",
    }


def is_code_path(path: str) -> bool:
    return path.endswith(".py")


def has_regression_coverage_evidence(tests_run: list[str]) -> bool:
    return any(_matches_regression_coverage_command(test) for test in tests_run)


def requires_regression_coverage_benchmark(repo_regression_benchmarks: dict[str, Any]) -> bool:
    coverage = repo_regression_benchmarks.get("coverage", {})
    return bool(coverage.get("command")) and coverage.get("status", "available") == "available"


def regression_coverage_command_text() -> str:
    return " ".join(REGRESSION_COVERAGE_COMMAND)


def _matches_regression_coverage_command(test: str) -> bool:
    normalized = " ".join(test.split())
    return (
        "pytest" in normalized
        and "--cov=asec" in normalized
        and "--cov-report=term-missing:skip-covered" in normalized
    )


def _repo_uses_asec_default_benchmark(config: Config, repo_path: str | None) -> bool:
    if repo_path is None:
        return True
    resolved = _resolved_path(repo_path)
    return resolved in {config.root.resolve(), Path.cwd().resolve()}


def _repo_uses_asec_default_benchmark_for_project(repo_path: str, config: Config | None) -> bool:
    resolved = _resolved_path(repo_path)
    allowed_roots = {Path.cwd().resolve()}
    if config is not None:
        allowed_roots.add(config.root.resolve())
    return resolved in allowed_roots


def _resolved_path(path: str) -> Path:
    return Path(path).expanduser().resolve()
