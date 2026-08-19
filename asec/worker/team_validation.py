"""Validation rules for worker-team internal task specs."""

from __future__ import annotations

from .team_specs import WorkerTeamTaskSpec


def validate_task_spec(spec: WorkerTeamTaskSpec) -> None:
    if not spec.title.strip():
        raise ValueError("worker team task title is required")
    if not spec.goal.strip():
        raise ValueError("worker team task goal is required")
    if not spec.owned_paths:
        raise ValueError("worker team task owned_paths must not be empty")


def validate_task_specs_dependencies(
    specs: list[WorkerTeamTaskSpec],
    *,
    existing_prior_titles: set[str] | None = None,
) -> None:
    seen_titles: set[str] = set()
    duplicate_titles: set[str] = set()
    for spec in specs:
        if spec.title in seen_titles:
            duplicate_titles.add(spec.title)
        seen_titles.add(spec.title)
    if duplicate_titles:
        duplicates = ", ".join(sorted(duplicate_titles))
        raise ValueError(f"worker team task titles must be unique: {duplicates}")

    prior_titles: set[str] = set(existing_prior_titles or set())
    for spec in specs:
        for dependency in spec.dependencies:
            if dependency not in prior_titles:
                raise ValueError(
                    "worker team task dependency must reference a prior internal task title: "
                    f"{spec.title} depends on {dependency}"
                )
        prior_titles.add(spec.title)
