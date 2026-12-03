from __future__ import annotations

from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class WorkerExecutionResult:
    worker_run_id: str
    result_ref: str
    model_invocation_ids: list[str]
    changed_files: list[str]
    out_of_scope_changes: list[str]
    failures: list[str]
    exit_code: int
    model: str | None
    tests_run: list[str] = field(default_factory=list)
    test_status: str = "not_run"

    def to_dict(self) -> dict[str, Any]:
        return {
            "worker_run_id": self.worker_run_id,
            "result_ref": self.result_ref,
            "model_invocation_ids": self.model_invocation_ids,
            "changed_files": self.changed_files,
            "out_of_scope_changes": self.out_of_scope_changes,
            "failures": self.failures,
            "exit_code": self.exit_code,
            "model": self.model,
            "tests_run": self.tests_run,
            "test_status": self.test_status,
        }


@dataclass(frozen=True)
class WorkspaceSnapshot:
    files: dict[str, str | None] = field(default_factory=dict)
    contents: dict[str, str | None] = field(default_factory=dict)

    def changed_paths(self, other: "WorkspaceSnapshot") -> list[str]:
        paths = sorted(set(self.files) | set(other.files))
        return [path for path in paths if self.files.get(path) != other.files.get(path)]


@dataclass(frozen=True)
class ToolTrace:
    request_id: str | None
    tool_name: str
    arguments: dict[str, Any]
    working_directory: str
    status: str
    exit_code: int | None
    summary: str
    stdout: str = ""
    stderr: str = ""
    error_class: str = "none"
    correction: str | None = None
    blocking: bool = False
    policy_outcome: dict[str, Any] | None = None

    def to_prompt_payload(self) -> dict[str, Any]:
        payload = {
            "request_id": self.request_id,
            "tool_name": self.tool_name,
            "arguments": self.arguments,
            "working_directory": self.working_directory,
            "status": self.status,
            "exit_code": self.exit_code,
            "summary": self.summary,
            "stdout": self.stdout,
            "stderr": self.stderr,
            "error_class": self.error_class,
        }
        if self.correction is not None:
            payload["correction"] = self.correction
        if self.policy_outcome is not None:
            payload["policy_outcome"] = self.policy_outcome
        return payload
