from __future__ import annotations

from dataclasses import dataclass
import re


_VAGUE_ACCEPTANCE = {
    "done",
    "works",
    "it works",
    "complete",
    "completed",
    "implemented",
    "tests pass",
    "all tests pass",
    "feature works",
}

_EXTERNAL_DEPENDENCY_MARKERS = {
    "approval",
    "approved",
    "availability",
    "available",
    "client",
    "external",
    "mounted",
    "operator",
    "source:",
    "source_",
    "waiver",
}

_EXECUTABLE_VALIDATION_MARKERS = {
    "pytest",
    "python",
    "npm",
    "pnpm",
    "yarn",
    "make",
    "cargo",
    "go test",
    "ruff",
    "mypy",
    "eslint",
    "vitest",
    "jest",
}

_STOPWORDS = {
    "a",
    "an",
    "and",
    "are",
    "as",
    "be",
    "by",
    "for",
    "from",
    "has",
    "have",
    "in",
    "into",
    "is",
    "it",
    "of",
    "on",
    "or",
    "that",
    "the",
    "to",
    "with",
}


@dataclass(frozen=True)
class ParentTaskContractReport:
    issues: list[str]

    @property
    def passed(self) -> bool:
        return not self.issues


def validate_parent_task_contract(
    *,
    title: str,
    goal: str,
    owned_paths: list[str],
    acceptance_criteria: list[str],
    test_expectations: list[str],
    dependencies: list[str] | None = None,
    prior_dependency_titles: set[str] | None = None,
    allow_external_dependencies: bool = True,
) -> ParentTaskContractReport:
    issues: list[str] = []
    if not _words(title):
        issues.append("title must describe the parent task")
    if len(_words(goal)) < 3:
        issues.append("goal must be a concrete parent requirement, not a short label")
    if not [path for path in owned_paths if isinstance(path, str) and path.strip()]:
        issues.append("owned_paths must identify at least one repository surface")
    if not acceptance_criteria:
        issues.append("acceptance_criteria must include at least one observable behavior")
    vague = [criterion for criterion in acceptance_criteria if _is_vague_acceptance(criterion)]
    if vague:
        issues.append("acceptance_criteria are too vague: " + "; ".join(vague))
    if not test_expectations:
        issues.append("test_expectations must name executable validation or concrete review evidence")
    elif not _validation_covers_acceptance(acceptance_criteria, test_expectations):
        issues.append(
            "test_expectations must either be executable commands or share concrete terms with acceptance_criteria"
        )
    if dependencies is not None:
        issues.extend(
            _dependency_issues(
                dependencies,
                prior_dependency_titles=prior_dependency_titles or set(),
                allow_external_dependencies=allow_external_dependencies,
            )
        )
    return ParentTaskContractReport(issues)


def _dependency_issues(
    dependencies: list[str],
    *,
    prior_dependency_titles: set[str],
    allow_external_dependencies: bool,
) -> list[str]:
    issues: list[str] = []
    for dependency in dependencies:
        if not isinstance(dependency, str) or not dependency.strip():
            issues.append("dependencies must contain non-empty strings")
            continue
        text = dependency.strip()
        if text in prior_dependency_titles:
            continue
        if text.startswith(("source_task:", "source:task:", "source_worker_run:", "source:worker_run:")):
            continue
        if allow_external_dependencies and _looks_external_dependency(text):
            continue
        issues.append(f"dependency must reference a prior task candidate title or source id: {text}")
    return issues


def _is_vague_acceptance(criterion: str) -> bool:
    normalized = " ".join(str(criterion).lower().split())
    return normalized in _VAGUE_ACCEPTANCE


def _looks_external_dependency(dependency: str) -> bool:
    normalized = dependency.lower()
    return any(marker in normalized for marker in _EXTERNAL_DEPENDENCY_MARKERS)


def _validation_covers_acceptance(acceptance_criteria: list[str], test_expectations: list[str]) -> bool:
    if any(_looks_executable_validation(expectation) for expectation in test_expectations):
        return True
    validation_tokens = set().union(*(_significant_tokens(expectation) for expectation in test_expectations))
    if not validation_tokens:
        return False
    for criterion in acceptance_criteria:
        criterion_tokens = _significant_tokens(criterion)
        if criterion_tokens and criterion_tokens.isdisjoint(validation_tokens):
            return False
    return True


def _looks_executable_validation(expectation: str) -> bool:
    normalized = " ".join(str(expectation).lower().split())
    return any(marker in normalized for marker in _EXECUTABLE_VALIDATION_MARKERS)


def _significant_tokens(text: str) -> set[str]:
    return {
        token
        for token in re.findall(r"[a-z0-9_]+", str(text).lower())
        if len(token) >= 3 and token not in _STOPWORDS
    }


def _words(text: str) -> list[str]:
    return [part for part in str(text).replace("_", " ").replace("-", " ").split() if part.strip()]
