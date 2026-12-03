from __future__ import annotations

import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

import pytest

from asec.decision_graph import (
    CaseSnapshot, Choice, ChoiceProposal, ChoiceValidation, Verification, available_choices, execute_proposed_choice, validate_choice,
    execute_case_choice, execute_worker_choice, get_case_projection, record_verification_evidence,
    record_case_stop, run_declared_verification,
)
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.model_clients.base import ModelResponse
from asec.decision_graph.worker_adapter import SERIAL_WORKER_SYSTEM_PROMPT
from asec.decision_graph.runner import _first_verifier_failure
from asec.worker.execution_results import WorkerExecutionResult
from tests.worker.dispatcher_fakes import PromptToolRequestClient
from tests.worker.dispatcher_helpers import copy_worker_prompt


FIXTURE_ROOT = Path(__file__).with_name("fixtures")


@pytest.mark.parametrize(
    ("snapshot", "expected"),
    [
        (CaseSnapshot(False, False, False), (Choice.INSPECT,)),
        (CaseSnapshot(True, False, False), (Choice.INSPECT,)),
        (CaseSnapshot(True, True, False), (Choice.IMPLEMENT,)),
        (CaseSnapshot(True, True, True), (Choice.VERIFY,)),
        (CaseSnapshot(True, True, True, Verification.FAILED), (Choice.REPAIR,)),
        (CaseSnapshot(True, True, True, Verification.PASSED), (Choice.STOP,)),
        (CaseSnapshot(True, True, True, missing_external_prerequisite=True), (Choice.REQUEST_INPUT,)),
        (CaseSnapshot(True, True, True, stopped=True), (Choice.STOP,)),
    ],
)
def test_available_choices_is_total_for_initial_evidence_states(snapshot, expected):
    assert available_choices(snapshot) == expected


def test_replays_the_successful_compact_live_case_history():
    fixture = json.loads((FIXTURE_ROOT / "notes_search_upgrade_terra.json").read_text(encoding="utf-8"))

    replayed = [
        [choice.value for choice in available_choices(CaseSnapshot(
            **{**step["evidence"], "verification": Verification(step["evidence"]["verification"])}
        ))]
        for step in fixture["steps"]
    ]

    assert replayed == [step["allowed_choices"] for step in fixture["steps"]]


def test_failed_verification_cannot_be_relabelled_as_generic_implementation():
    snapshot = CaseSnapshot(True, True, True, Verification.FAILED)

    result = validate_choice(snapshot, ChoiceProposal("implement", "try again"))

    assert result.accepted is False
    assert result.allowed_choices == (Choice.REPAIR,)


def test_unknown_model_choice_does_not_change_the_available_choices():
    snapshot = CaseSnapshot(True, True, False)

    result = validate_choice(snapshot, ChoiceProposal("replan_parent"))

    assert result.accepted is False
    assert result.choice is None
    assert result.allowed_choices == (Choice.IMPLEMENT,)
    assert result.reason == "unknown choice"


def test_valid_model_choice_is_accepted_without_interpreting_its_reason():
    snapshot = CaseSnapshot(True, True, True)

    result = validate_choice(snapshot, ChoiceProposal("verify", "the change looks complete"))

    assert result.accepted is True
    assert result.choice is Choice.VERIFY


def test_only_runtime_verification_evidence_can_make_stop_available():
    snapshot = CaseSnapshot(True, True, True)

    result = validate_choice(snapshot, ChoiceProposal("stop", "the specs should pass"))

    assert result.accepted is False
    assert result.allowed_choices == (Choice.VERIFY,)


def test_serial_runtime_rejects_an_invalid_proposal_without_calling_an_executor():
    called = False

    async def executor(choice):
        nonlocal called
        called = True
        return CaseSnapshot(True, True, False)

    step = asyncio.run(execute_proposed_choice(
        CaseSnapshot(True, True, False), ChoiceProposal("replan_parent"), executor=executor
    ))

    assert called is False
    assert step.after is None
    assert step.next_choices == (Choice.IMPLEMENT,)


def test_serial_runtime_derives_the_next_choice_from_executor_evidence():
    async def executor(choice):
        assert choice is Choice.IMPLEMENT
        return CaseSnapshot(True, True, True)

    step = asyncio.run(execute_proposed_choice(
        CaseSnapshot(True, True, False), ChoiceProposal("implement"), executor=executor
    ))

    assert step.validation.accepted is True
    assert step.next_choices == (Choice.VERIFY,)


def test_declared_verification_is_runtime_evidence_not_a_model_claim(tmp_path):
    evidence = asyncio.run(run_declared_verification(
        tmp_path,
        ["python", "-c", "print('verified')"],
        timeout_seconds=10,
    ))

    assert evidence.command == ("python", "-c", "print('verified')")
    assert evidence.status is Verification.PASSED
    assert evidence.stdout == "verified\n"


def test_failed_declared_verification_exposes_the_actual_output(tmp_path):
    evidence = asyncio.run(run_declared_verification(
        tmp_path,
        [sys.executable, "-c", "import sys; print('broken'); sys.exit(2)"],
        timeout_seconds=10,
    ))

    assert evidence.status is Verification.FAILED
    assert evidence.exit_code == 2
    assert evidence.stdout == "broken\n"


def test_unavailable_declared_verification_is_runtime_failure_evidence(tmp_path):
    evidence = asyncio.run(run_declared_verification(
        tmp_path, ["asec-command-that-does-not-exist"], timeout_seconds=10,
    ))

    assert evidence.status is Verification.FAILED
    assert evidence.exit_code == 127
    assert evidence.error_class == "dependency_blocked"


def test_worker_adapter_only_runs_implementation_choices_and_returns_observed_changes(monkeypatch):
    async def fake_worker_execution(*args, **kwargs):
        assert kwargs["metadata"] == {"decision_graph": {"choice": "implement"}}
        return WorkerExecutionResult("run", "artifact", [], ["package/core.py"], [], [], 0, "fake")

    monkeypatch.setattr("asec.decision_graph.worker_adapter.execute_worker_task_async", fake_worker_execution)

    evidence = asyncio.run(execute_worker_choice(
        object(), object(), task_id="task", client=object(), choice=Choice.IMPLEMENT,
        contract={"owned_paths": ["package"]}, max_tool_rounds=1,
    ))

    assert evidence.snapshot.has_changed_files is True
    assert evidence.snapshot.has_writable_scope is True
    with pytest.raises(ValueError, match="implement or repair"):
        asyncio.run(execute_worker_choice(
            object(), object(), task_id="task", client=object(), choice=Choice.VERIFY,
            contract={"owned_paths": ["package"]}, max_tool_rounds=1,
        ))


def test_case_projection_reuses_task_records_without_a_new_case_schema(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn, config,
        TaskCreate(
            project_id=project_id, title="Case", goal="Inspect first", owner_role="engineer",
            owned_paths=["src"], acceptance_criteria=["context is inspected"],
        ),
    )

    projection = get_case_projection(conn, config, task_id=task_id)

    assert projection["case_id"] == task_id
    assert projection["runs"] == []
    assert projection["available_choices"] == ["inspect"]


def test_case_projection_requests_operator_input_for_missing_capability(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn, config,
        TaskCreate(
            project_id=project_id, title="Blocked", goal="Needs a tool", owner_role="engineer",
            owned_paths=["src"], acceptance_criteria=["tool is available"], required_capabilities=["missing_tool"],
        ),
    )

    projection = get_case_projection(conn, config, task_id=task_id)

    assert projection["missing_capabilities"] == ["missing_tool"]
    assert projection["available_choices"] == ["request_input"]

    first = asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="request_input"))
    second = asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="request_input"))

    assert first.request_artifact_id is not None
    assert second.request_artifact_id == first.request_artifact_id


def test_operator_stop_is_persisted_and_overrides_the_next_case_choice(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn, config,
        TaskCreate(project_id=project_id, title="Stop", goal="Stop", owner_role="engineer", owned_paths=["src"], acceptance_criteria=["stopped"]),
    )

    artifact_id = record_case_stop(conn, config, task_id=task_id, reason="operator ended this experiment")
    projection = get_case_projection(conn, config, task_id=task_id)

    assert artifact_id
    assert projection["available_choices"] == ["stop"]
    assert projection["history"][-1]["kind"] == "stop"


def test_case_projection_uses_persisted_runtime_verification(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn, config,
        TaskCreate(project_id=project_id, title="Case", goal="Verify", owner_role="engineer", owned_paths=["src"], acceptance_criteria=["verified"]),
    )
    evidence = asyncio.run(run_declared_verification(config.root, ["python", "-c", "print('ok')"], timeout_seconds=10))
    record_verification_evidence(conn, config, task_id=task_id, project_id=project_id, evidence=evidence)

    projection = get_case_projection(conn, config, task_id=task_id)

    assert projection["verification"] == "passed"


def test_inspect_choice_builds_context_from_observed_project_map(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn, config,
        TaskCreate(
            project_id=project_id, title="Inspect", goal="Build context", owner_role="engineer",
            owned_paths=["src"], acceptance_criteria=["context is available"],
        ),
    )
    scanned: list[str] = []
    assembled: list[str] = []

    async def fake_scan(_conn, _config, map_id, *, actor):
        assert actor == "decision_graph"
        scanned.append(map_id)
        return {"file_count": 1}

    def fake_assemble(_conn, _config, observed_task_id, *, actor):
        assert actor == "decision_graph"
        assembled.append(observed_task_id)
        return {"context_bundle_id": "context"}

    monkeypatch.setattr(
        "asec.decision_graph.runner.list_codebase_maps",
        lambda _conn, *, project_id: [{"id": "map-ready", "status": "ready"}, {"id": "map-stale", "status": "pending"}],
    )
    monkeypatch.setattr("asec.decision_graph.runner.scan_codebase_map_async", fake_scan)
    monkeypatch.setattr("asec.decision_graph.runner.assemble_task_context", fake_assemble)

    result = asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="inspect"))

    assert result.choice is Choice.INSPECT
    assert scanned == ["map-stale"]
    assert assembled == [task_id]


def test_repair_receives_runtime_verifier_output_not_a_new_planner_summary(monkeypatch, conn, config):
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn, config,
        TaskCreate(
            project_id=project_id, title="Repair", goal="Fix the failing check", owner_role="engineer",
            owned_paths=["src"], acceptance_criteria=["check passes"],
        ),
    )
    failed = asyncio.run(run_declared_verification(
        config.root, [sys.executable, "-c", "import sys; print('actual failure'); sys.exit(1)"], timeout_seconds=10,
    ))
    record_verification_evidence(conn, config, task_id=task_id, project_id=project_id, evidence=failed)
    contract: dict[str, object] = {}

    async def fake_worker(*_args, **kwargs):
        contract.update(kwargs["contract"])
        return SimpleNamespace(execution=SimpleNamespace(worker_run_id="serial-run"))

    monkeypatch.setattr(
        "asec.decision_graph.runner.validate_case_choice",
        lambda *_args, **_kwargs: ChoiceValidation(True, Choice.REPAIR, (Choice.REPAIR,)),
    )
    monkeypatch.setattr("asec.decision_graph.runner.execute_worker_choice", fake_worker)
    monkeypatch.setattr("asec.decision_graph.runner.get_case_projection", lambda *_args, **_kwargs: {"available_choices": ["verify"]})

    result = asyncio.run(execute_case_choice(
        conn, config, task_id=task_id, choice_id="repair", client=object(), max_tool_rounds=1,
    ))

    assert result.worker_run_id == "serial-run"
    assert "actual failure" in str(contract["verification_failure"])


def test_repair_failure_slice_selects_only_the_first_pytest_failure():
    report = """============================= test session starts ==============================
____________________________ test_first_boundary _____________________________

    def test_first_boundary():
>       assert False, \"first issue\"
E       AssertionError: first issue

specs/test_boundaries.py:4: AssertionError
____________________________ test_second_boundary ____________________________

    def test_second_boundary():
>       assert False, \"second issue\"
E       AssertionError: second issue

specs/test_boundaries.py:9: AssertionError
=========================== short test summary info ============================
FAILED specs/test_boundaries.py::test_first_boundary - AssertionError: first issue
FAILED specs/test_boundaries.py::test_second_boundary - AssertionError: second issue
"""

    sliced = _first_verifier_failure(report)

    assert "Repair only this verifier failure" in sliced
    assert "specs/test_boundaries.py::test_first_boundary" in sliced
    assert "first issue" in sliced
    assert "test_second_boundary" not in sliced


def test_serial_runner_walks_inspect_implement_verify_without_scheduler(conn, config):
    copy_worker_prompt(config)
    (config.root / "pkg").mkdir()
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn, config,
        TaskCreate(
            project_id=project_id, title="Serial change", goal="Write the owned module", owner_role="engineer",
            owned_paths=["pkg"], acceptance_criteria=["module exists"],
            test_expectations=[
                "python -c \"from pathlib import Path; assert Path('pkg/module.py').exists()\"",
                "python -c \"from pathlib import Path; assert Path('pkg/module.py').read_text()\"",
            ],
        ),
    )

    inspected = asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="inspect"))
    client = PromptToolRequestClient()
    implemented = asyncio.run(execute_case_choice(
        conn, config, task_id=task_id, choice_id="implement", client=client, max_tool_rounds=2,
    ))
    assert implemented.projection["available_choices"] == ["verify"], implemented.projection
    verified = asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="verify"))

    assert inspected.projection["available_choices"] == ["implement"]
    assert implemented.worker_run_id is not None
    assert client.requests[0].system_prompt == SERIAL_WORKER_SYSTEM_PROMPT
    assert len(client.requests[0].system_prompt or "") < 1_500
    assert '"tool_name":"read_file"' in client.requests[0].system_prompt
    assert "`edit_file` with `{path,old,new}`" in client.requests[0].system_prompt
    assert "`start_line` and `end_line`" in client.requests[0].system_prompt
    assert json.loads(client.requests[0].prompt)["prompt_mode"] == "small_task_initial"
    assert len(client.requests[0].prompt) < 12_000
    assert len(client.requests) == 1
    assert verified.projection["verification"] == "passed"
    assert verified.projection["available_choices"] == ["stop"]
    assert [entry["kind"] for entry in verified.projection["history"]] == ["inspect", "work", "verify", "verify"]


def test_serial_runner_repairs_from_failed_runtime_verification(conn, config):
    class RepairingClient:
        async def complete(self, request):
            payload = json.loads(request.prompt)
            repaired = bool(payload["plan"].get("verification_failure"))
            if not payload["tool_loop"]["tool_traces"]:
                return ModelResponse(
                    content=json.dumps({"tool_execution_requests": [{
                        "tool_name": "write_file",
                        "arguments": {"path": "pkg/module.py", "content": "VALUE = 'repaired'\n" if repaired else "VALUE = 'initial'\n"},
                        "working_directory": ".",
                    }]}),
                    exit_code=0,
                    model="repairing-fake",
                )
            return ModelResponse(
                content=json.dumps({"worker_result": {
                    "tests_run": ["python -m pytest specs"], "test_status": "passed", "failures": [],
                    "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                }}),
                exit_code=0,
                model="repairing-fake",
            )

    copy_worker_prompt(config)
    (config.root / "pkg").mkdir()
    specs = config.root / "specs"
    specs.mkdir()
    (specs / "test_module.py").write_text(
        "from pathlib import Path\n\ndef test_value():\n    assert Path('pkg/module.py').read_text() == \"VALUE = 'repaired'\\n\"\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn, config,
        TaskCreate(
            project_id=project_id, title="Repair serial change", goal="Repair the module", owner_role="engineer",
            owned_paths=["pkg"], acceptance_criteria=["repaired value"], test_expectations=["python -m pytest specs"],
        ),
    )
    client = RepairingClient()

    asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="inspect"))
    asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="implement", client=client, max_tool_rounds=2))
    failed = asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="verify"))
    repaired = asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="repair", client=client, max_tool_rounds=2))
    passed = asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="verify"))

    assert failed.projection["available_choices"] == ["repair"]
    assert repaired.worker_run_id is not None
    assert passed.projection["available_choices"] == ["stop"]
    assert [entry["kind"] for entry in passed.projection["history"]] == ["inspect", "work", "verify", "work", "verify"]


def test_failed_verifier_keeps_a_no_change_repair_on_the_repair_edge(conn, config):
    """A no-op repair cannot hide a still-failing declared verifier."""
    copy_worker_prompt(config)
    (config.root / "pkg").mkdir()
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id, title="Keep repairing", goal="Repair the module", owner_role="engineer",
            owned_paths=["pkg"], acceptance_criteria=["module repaired"],
            test_expectations=["python -m pytest specs"],
        ),
    )

    asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="inspect"))
    failed = asyncio.run(run_declared_verification(
        config.root, [sys.executable, "-c", "import sys; sys.exit(1)"], timeout_seconds=10,
    ))
    record_verification_evidence(conn, config, task_id=task_id, project_id=project_id, evidence=failed)

    class NoChangeClient:
        async def complete(self, request):
            return ModelResponse(
                content=json.dumps({"worker_result": {
                    "tests_run": [], "test_status": "not_run", "failures": [],
                    "deliverables": [{
                        "id": "D1", "type": "no_change_decision", "description": "No edit made.",
                        "required": True, "status": "satisfied", "evidence": [],
                    }],
                }}),
                exit_code=0,
                model="no-change-fake",
            )

    repaired = asyncio.run(execute_case_choice(
        conn, config, task_id=task_id, choice_id="repair", client=NoChangeClient(), max_tool_rounds=1,
    ))

    assert repaired.projection["verification"] == "failed"
    assert repaired.projection["requires_operator_input"] is False
    assert repaired.projection["available_choices"] == ["repair"]


def test_retryable_supervised_tool_failure_exposes_repair_not_operator_input(conn, config):
    class ExactMatchFailureClient:
        def __init__(self):
            self.calls = 0

        async def complete(self, request):
            self.calls += 1
            if self.calls == 1:
                return ModelResponse(
                    content=json.dumps({"tool_execution_requests": [{
                        "tool_name": "edit_file",
                        "arguments": {"path": "pkg/module.py", "old": "missing exact text\n", "new": "VALUE = 'new'\n"},
                        "working_directory": ".",
                    }]}),
                    exit_code=0,
                    model="tool-failure-fake",
                )
            return ModelResponse(
                content=json.dumps({"worker_result": {"tests_run": [], "test_status": "not_run", "failures": []}}),
                exit_code=0,
                model="tool-failure-fake",
            )

    copy_worker_prompt(config)
    package = config.root / "pkg"
    package.mkdir()
    (package / "module.py").write_text("VALUE = 'old'\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id, title="Repair failed edit", goal="Update module", owner_role="engineer",
            owned_paths=["pkg"], acceptance_criteria=["module updated"], test_expectations=[],
        ),
    )

    asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="inspect"))
    result = asyncio.run(execute_case_choice(
        conn, config, task_id=task_id, choice_id="implement", client=ExactMatchFailureClient(), max_tool_rounds=2,
    ))

    assert result.projection["available_choices"] == ["repair"]
    assert result.projection["requires_operator_input"] is False
    assert "edit_file old text" in result.projection["repairable_failure"]

    repeated = asyncio.run(execute_case_choice(
        conn, config, task_id=task_id, choice_id="repair", client=ExactMatchFailureClient(), max_tool_rounds=2,
    ))

    assert repeated.projection["available_choices"] == ["request_input"]
    assert repeated.projection["requires_operator_input"] is True


def test_unavailable_runtime_verifier_requests_input_not_repair(conn, config):
    copy_worker_prompt(config)
    (config.root / "pkg").mkdir()
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id, title="Missing verifier", goal="Write the module", owner_role="engineer",
            owned_paths=["pkg"], acceptance_criteria=["module exists"], test_expectations=["missing-asec-verifier"],
        ),
    )

    asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="inspect"))
    asyncio.run(execute_case_choice(
        conn, config, task_id=task_id, choice_id="implement", client=PromptToolRequestClient(), max_tool_rounds=2,
    ))
    verified = asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="verify"))

    assert verified.projection["verification"] == "failed"
    assert verified.projection["missing_capabilities"] == ["declared_verifier"]
    assert verified.projection["available_choices"] == ["request_input"]


def test_serial_case_marks_undispatched_valid_tool_request_repairable(conn, config, monkeypatch):
    """A supervisor drop must not look like a worker's no-change decision."""
    class EditClient:
        async def complete(self, request):
            return ModelResponse(
                content=json.dumps({"tool_execution_requests": [{
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "VALUE = 'new'\n"},
                    "working_directory": ".",
                }]}),
                exit_code=0,
                model="undispatched-tool-fake",
            )

    copy_worker_prompt(config)
    (config.root / "pkg").mkdir()
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id, title="Dispatch safeguard", goal="Write the module", owner_role="engineer",
            owned_paths=["pkg"], acceptance_criteria=["module exists"], test_expectations=[],
        ),
    )

    def drop_requests(*args, **kwargs):
        return [], [], []

    monkeypatch.setattr("asec.worker.worker_execution.execute_reported_tool_requests", drop_requests)
    asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="inspect"))
    result = asyncio.run(execute_case_choice(
        conn, config, task_id=task_id, choice_id="implement", client=EditClient(), max_tool_rounds=1,
    ))

    assert result.projection["latest_changed_files"] == []
    assert result.projection["requires_operator_input"] is False
    assert result.projection["available_choices"] == ["repair"]
    assert "supervised tool request was not dispatched: write_file" in result.projection["repairable_failure"]



def test_out_of_scope_write_is_rejected_without_mutating_the_case(conn, config):
    class OutOfScopeClient:
        async def complete(self, request):
            return ModelResponse(
                content=json.dumps({"tool_execution_requests": [{
                    "tool_name": "write_file",
                    "arguments": {"path": "outside.py", "content": "VALUE = 'wrong scope'\n"},
                    "working_directory": ".",
                }]}),
                exit_code=0,
                model="out-of-scope-fake",
            )

    copy_worker_prompt(config)
    (config.root / "pkg").mkdir()
    project_id = create_project(conn, config, ProjectCreate("Case", "Decision graph", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id, title="Scoped change", goal="Change only the package", owner_role="engineer",
            owned_paths=["pkg"], acceptance_criteria=["package changed"], test_expectations=[],
        ),
    )

    asyncio.run(execute_case_choice(conn, config, task_id=task_id, choice_id="inspect"))
    result = asyncio.run(execute_case_choice(
        conn, config, task_id=task_id, choice_id="implement", client=OutOfScopeClient(), max_tool_rounds=1,
    ))

    assert not (config.root / "outside.py").exists()
    assert result.projection["latest_changed_files"] == []
    assert result.projection["available_choices"] == ["repair"]
