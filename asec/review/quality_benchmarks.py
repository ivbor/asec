from __future__ import annotations

import json
import sqlite3
import uuid
from typing import Any

from ..monitoring.artifacts import now
from ..monitoring.audit import record_event
from ..runtime.config import Config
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


def define_initial_project_quality_benchmarks(
    conn: sqlite3.Connection,
    config: Config,
    *,
    project_id: str,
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
    benchmark = default_repo_regression_benchmarks()["coverage"]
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


def get_project_regression_benchmarks(conn: sqlite3.Connection, project_id: str) -> dict[str, Any]:
    row = review_repo.get_project_quality_benchmark(conn, project_id=project_id, name="repo_regression_coverage")
    if row is None:
        benchmark = default_repo_regression_benchmarks()
        benchmark["source"] = "default_fallback"
        return benchmark
    metadata = json.loads(row["metadata"] or "{}")
    timeout_seconds = metadata.get("timeout_seconds", REGRESSION_COVERAGE_TIMEOUT_SECONDS)
    return {
        "code_change_policy": "If a worker changes Python code, it must run the repo regression coverage benchmark.",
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
        },
        "source": "project_quality_benchmarks",
    }


def is_code_path(path: str) -> bool:
    return path.endswith(".py")


def has_regression_coverage_evidence(tests_run: list[str]) -> bool:
    return any(_matches_regression_coverage_command(test) for test in tests_run)


def regression_coverage_command_text() -> str:
    return " ".join(REGRESSION_COVERAGE_COMMAND)


def _matches_regression_coverage_command(test: str) -> bool:
    normalized = " ".join(test.split())
    return (
        "pytest" in normalized
        and "--cov=asec" in normalized
        and "--cov-report=term-missing:skip-covered" in normalized
    )
