from __future__ import annotations

import json
from pathlib import Path

from asec.model_clients.base import ModelRequest, ModelResponse
from asec.review.quality_benchmarks import regression_coverage_command_text
from asec.worker.team_specs import (
    DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
    DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
)


def _validation_tests(payload: dict) -> list[str]:
    obligations = payload.get("task", {}).get("validation_obligations", [])
    if isinstance(obligations, list):
        for obligation in obligations:
            if not isinstance(obligation, dict):
                continue
            verifiers = obligation.get("verifiers", [])
            if isinstance(verifiers, list) and verifiers:
                return [str(verifier) for verifier in verifiers]
    expectations = payload.get("task", {}).get("test_expectations", [])
    if isinstance(expectations, list) and expectations:
        return [str(expectation) for expectation in expectations]
    return [regression_coverage_command_text()]


def _satisfied_obligations(payload: dict, tests_run: list[str]) -> list[dict]:
    obligations = payload.get("task", {}).get("validation_obligations", [])
    if not isinstance(obligations, list):
        return []
    return [
        {
            "id": str(obligation.get("id")),
            "status": "satisfied",
            "evidence": [{"type": "test_result", "ref": tests_run[0], "status": "passed"}],
        }
        for obligation in obligations
        if isinstance(obligation, dict) and tests_run
    ]


class PromptEditingClient:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        path = payload["task"]["owned_paths"][0].rstrip("/") + "/module.py"
        root = Path(request.working_directory or self.root)
        (root / path).parent.mkdir(parents=True, exist_ok=True)
        (root / path).write_text(
            f"VALUE = {payload['task']['title']!r}\n",
            encoding="utf-8",
        )
        tests_run = _validation_tests(payload)

        return ModelResponse(
            content=json.dumps(
                {
                    "worker_result": {
                        "tests_run": tests_run,
                        "test_status": "passed",
                        "failures": [],
                        "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                        "validation_obligations": _satisfied_obligations(payload, tests_run),
                        "notes": "done",
                    }
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class PromptToolRequestClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        path = payload["task"]["owned_paths"][0].rstrip("/") + "/module.py"
        tests_run = _validation_tests(payload)
        if len(self.requests) > 1:
            return ModelResponse(
                content=json.dumps(
                    {
                        "tool_execution_requests": [],
                        "worker_result": {
                            "tests_run": tests_run,
                            "test_status": "passed",
                            "failures": [],
                            "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                            "validation_obligations": _satisfied_obligations(payload, tests_run),
                            "notes": "tool execution complete",
                        },
                    }
                ),
                exit_code=0,
                model="fake-worker",
            )
        return ModelResponse(
            content=json.dumps(
                {
                    "tool_execution_requests": [
                        {
                            "tool_name": "write_file",
                            "arguments": {"path": path, "content": f"VALUE = {payload['task']['title']!r}\n"},
                            "working_directory": ".",
                        }
                    ],
                    "worker_result": {
                        "tests_run": [],
                        "test_status": "not_run",
                        "failures": [],
                        "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                        "notes": "requested tool execution",
                    },
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class AsyncPromptToolRequestClient(PromptToolRequestClient):
    async def complete(self, request: ModelRequest) -> ModelResponse:
        return await super().complete(request)


class RetryThenPassClient:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        path = payload["task"]["owned_paths"][0].rstrip("/") + "/module.py"
        tests_run = _validation_tests(payload)
        if len(self.requests) == 1:
            (self.root / path).write_text("VALUE = 'needs-review'\n", encoding="utf-8")
            return ModelResponse(
                content=json.dumps(
                    {
                        "worker_result": {
                            "tests_run": [],
                            "test_status": "not_run",
                            "failures": [],
                            "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                            "notes": "first attempt missed regression evidence",
                        }
                    }
                ),
                exit_code=0,
                model="fake-worker",
            )
        return ModelResponse(
            content=json.dumps(
                {
                    "worker_result": {
                        "tests_run": tests_run,
                        "test_status": "passed",
                        "failures": [],
                        "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                        "validation_obligations": _satisfied_obligations(payload, tests_run),
                        "notes": "retry added benchmark evidence",
                    }
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class AlwaysIncompleteClient:
    def __init__(self, root: Path) -> None:
        self.root = root
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        path = payload["task"]["owned_paths"][0].rstrip("/") + "/module.py"
        (self.root / path).write_text(f"VALUE = 'attempt-{len(self.requests)}'\n", encoding="utf-8")
        return ModelResponse(
            content=json.dumps(
                {
                    "worker_result": {
                        "tests_run": [],
                        "test_status": "not_run",
                        "failures": [],
                        "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                        "notes": "changed code without regression evidence",
                    }
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class StructuredBlockerClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        return ModelResponse(
            content=json.dumps(
                {
                    "worker_result": {
                        "changed_files": [],
                        "tests_run": [],
                        "test_status": "blocked",
                        "failures": ["missing owned path"],
                        "acceptance_criteria_coverage": [],
                        "blocker_report": {
                            "blocker_type": "missing_owned_path",
                            "blocked_on": "pkg/generated.py",
                            "evidence": ["the internal task requires a generated module outside owned paths"],
                            "why_worker_cannot_continue": "writing that module would exceed approved scope",
                            "recommended_repair": "extend owned paths before retrying this team task",
                            "suggested_task_candidate": {
                                "title": "Authorize generated module path",
                                "goal": "Allow the team task to create the generated module.",
                                "owner_role": payload["task"]["owner_role"],
                                "owned_paths": ["pkg", "pkg/generated.py"],
                                "acceptance_criteria": ["generated module path is authorized"],
                            },
                        },
                    }
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class AsyncPromptEditingClient(PromptEditingClient):
    async def complete(self, request: ModelRequest) -> ModelResponse:
        return await super().complete(request)


class DecompositionClient:
    def __init__(self, content: dict | str) -> None:
        self.content = content
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        content = self.content if isinstance(self.content, str) else json.dumps(self.content)
        return ModelResponse(content=content, exit_code=0, model="fake-team-lead")


class NoCallTeamLeadClient:
    async def complete(self, request: ModelRequest) -> ModelResponse:
        raise AssertionError("small bugfix fast path should not call team-lead decomposition")


class NoCallWorkerClient:
    async def complete(self, request: ModelRequest) -> ModelResponse:
        raise AssertionError("direct validation should not call the worker model")


class QueuedDecompositionClient:
    def __init__(self, contents: list[dict | str]) -> None:
        self.contents = list(contents)
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        if not self.contents:
            raise AssertionError("unexpected decomposition request")
        content = self.contents.pop(0)
        payload = content if isinstance(content, str) else json.dumps(content)
        return ModelResponse(content=payload, exit_code=0, model="fake-team-lead")


class PromptDecompositionClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        parent = payload["parent_task"]
        criteria = parent["acceptance_criteria"] or [parent["goal"]]
        key = "team_packages" if "team_packages" in payload.get("output_contract", {}) else "internal_tasks"
        items = [
            {
                "title": parent["title"] if len(criteria) == 1 else f"{parent['title']} [{index}/{len(criteria)}]",
                "goal": f"Implement this worker-team package: {criterion}",
                "owned_paths": parent["owned_paths"],
                "acceptance_criteria": [criterion],
                "test_expectations": parent["test_expectations"],
                "focused_validation": [f"focused evidence for {criterion}"],
                "assigned_role": parent["owner_role"],
                "team_lead_role": "team_lead",
                "estimated_reads": min(len(parent["owned_paths"]), DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK),
                "estimated_writes": min(len(parent["owned_paths"]), DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK),
                "split_reason": "Split by acceptance criterion within worker read/write budget.",
                "parallel_group": "acceptance-criteria",
                "estimated_worker_slices": 1,
                "max_estimated_reads_per_worker": DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
                "max_estimated_writes_per_worker": DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
                "integration_notes": ["Integrates through package acceptance evidence."],
                "coordination_risks": ["Preserve parent task acceptance criteria."],
            }
            for index, criterion in enumerate(criteria, start=1)
        ]
        for item in items:
            if key == "team_packages":
                item.pop("assigned_role", None)
            else:
                item.pop("team_lead_role", None)
        return ModelResponse(
            content=json.dumps({key: items, "rationale": "Split by acceptance criteria."}),
            exit_code=0,
            model="fake-team-lead",
        )
