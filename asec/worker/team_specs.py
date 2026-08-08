from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK = 8
DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK = 4
DEFAULT_MAX_INTERNAL_WORKER_TEAM_TASKS = 12


@dataclass(frozen=True)
class WorkerTeamTaskSpec:
    title: str
    goal: str
    owned_paths: list[str]
    acceptance_criteria: list[str]
    test_expectations: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    assigned_role: str = "worker"
    metadata: dict[str, Any] = field(default_factory=dict)

