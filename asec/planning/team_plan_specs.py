from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class EngineeringTeamPackageSpec:
    title: str
    goal: str
    owned_paths: list[str]
    acceptance_criteria: list[str]
    test_expectations: list[str] = field(default_factory=list)
    dependencies: list[str] = field(default_factory=list)
    team_lead_role: str = "team_lead"
    metadata: dict[str, Any] = field(default_factory=dict)
