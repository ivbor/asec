from __future__ import annotations

from asec.monitoring.artifacts import write_artifact
from asec.control.tasks import get_task
from asec.worker.team_evidence import worker_team_memory_packet
from asec.worker.team_specs import (
    DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK,
    DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK,
    WorkerTeamTaskSpec,
)
from asec.worker.worker_teams import (
    _needs_verification_continuation,
    _prior_changed_files,
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_tasks,
    list_worker_team_tasks,
    worker_team_task_plan,
)
from tests.worker.dispatcher_helpers import create_ready_dispatch_task


def test_worker_team_task_plan_includes_effort_budget():
    plan = worker_team_task_plan(
        {
            "id": "team-task-1",
            "sequence": 1,
            "title": "Extract CLI parser",
            "goal": "Move parser setup into a focused module.",
            "owned_paths": ["asec/cli.py", "tests/interfaces/test_worker_cli.py"],
            "acceptance_criteria": ["parser setup is extracted"],
            "test_expectations": ["pytest tests/interfaces/test_worker_cli.py -q"],
            "metadata": {
                "estimated_reads": 3,
                "estimated_writes": 2,
                "split_reason": "Parser setup is one cohesive slice.",
                "parallel_group": "cli-refactor",
            },
        },
        parent_plan={"summary": "Refactor large CLI file."},
    )

    assert plan["worker_effort_budget"]["estimated_reads"] == 3
    assert plan["worker_effort_budget"]["estimated_writes"] == 2
    assert plan["worker_effort_budget"]["max_reads"] == DEFAULT_MAX_ESTIMATED_READS_PER_WORKER_TASK
    assert plan["worker_effort_budget"]["max_writes"] == DEFAULT_MAX_ESTIMATED_WRITES_PER_WORKER_TASK
    assert plan["worker_effort_budget"]["split_reason"] == "Parser setup is one cohesive slice."
    assert plan["implementation_pressure"]["required"] is True
    assert plan["implementation_pressure"]["discovery_only_slice"] is False


def test_worker_team_task_plan_marks_discovery_only_slice():
    plan = worker_team_task_plan(
        {
            "id": "team-task-1",
            "sequence": 1,
            "title": "Find parser candidate files",
            "goal": "Locate files that may contain parser wiring.",
            "owned_paths": ["pkg"],
            "acceptance_criteria": ["candidate files are identified"],
            "test_expectations": [],
            "metadata": {"implementation_pressure": True, "estimated_reads": 4, "estimated_writes": 0},
        },
        parent_plan={"summary": "Refactor parser wiring."},
    )

    assert plan["implementation_pressure"]["required"] is True
    assert plan["implementation_pressure"]["discovery_only_slice"] is True
    assert any("Do not report completion merely because candidate files were found" in rule for rule in plan["implementation_pressure"]["rules"])


def test_worker_team_task_plan_includes_team_memory():
    plan = worker_team_task_plan(
        {
            "id": "team-task-2",
            "sequence": 2,
            "title": "Use prior evidence",
            "goal": "Use accepted discovery facts.",
            "owned_paths": ["pkg"],
            "acceptance_criteria": ["prior accepted facts are cited"],
            "test_expectations": [],
        },
        parent_plan={"summary": "Parent task"},
        team_memory={
            "schema_version": 1,
            "accepted_results": [
                {
                    "internal_task_id": "team-task-1",
                    "title": "Identify target",
                    "accepted_facts": ["target file is pkg/module.py"],
                    "result_ref": "artifact-1",
                }
            ],
        },
    )

    assert plan["team_memory"]["accepted_results"][0]["accepted_facts"] == ["target file is pkg/module.py"]


def test_worker_team_task_plan_compacts_repair_metadata():
    long_failure = " ".join(["AssertionError: expected timeout snippet"] * 60)
    plan = worker_team_task_plan(
        {
            "id": "team-task-repair",
            "sequence": 2,
            "title": "Repair snippet",
            "goal": "Repair the snippet behavior.",
            "owned_paths": ["pkg"],
            "acceptance_criteria": ["snippet includes query"],
            "test_expectations": ["python -m pytest specs"],
            "metadata": {
                "estimated_writes": 1,
                "repair_failure": long_failure,
                "prior_changed_files": [f"pkg/file_{index}.py" for index in range(12)],
                "retry_policy": {
                    "blocker_type": "implementation_repair",
                    "mode": "implementation_repair",
                    "owner": "worker_team",
                    "retryable": True,
                    "reason": "repair the implementation contract",
                },
            },
        },
        parent_plan={"summary": "Parent task"},
    )

    metadata = plan["team_task"]["metadata"]
    assert len(metadata["repair_failure"]) <= 400
    assert len(metadata["prior_changed_files"]) == 8
    assert metadata["retry_policy"] == {
        "blocker_type": "implementation_repair",
        "mode": "implementation_repair",
        "reason": "repair the implementation contract",
    }


def test_worker_team_task_plan_includes_no_change_deliverable_guidance():
    plan = worker_team_task_plan(
        {
            "id": "team-task-1",
            "sequence": 1,
            "title": "Verify CLI test fix",
            "goal": "Run focused and file-level CLI tests without changing files.",
            "owned_paths": ["tests/interfaces/test_worker_cli.py"],
            "acceptance_criteria": ["focused and file-level tests pass"],
            "test_expectations": [".venv/bin/python -m pytest tests/interfaces/test_worker_cli.py -q"],
        },
        parent_plan={"summary": "Fix worker-review CLI test fixture."},
    )

    assert "deliverable_guidance" in plan
    assert "analysis_report" in plan["deliverable_guidance"]["no_file_change_types"]
    assert "no_change_decision" in plan["deliverable_guidance"]["no_file_change_types"]
    assert any("verification-only" in rule for rule in plan["deliverable_guidance"]["rules"])


def test_worker_team_task_plan_makes_verification_only_retry_explicit():
    plan = worker_team_task_plan(
        {
            "id": "team-task-verification",
            "sequence": 1,
            "title": "Verify documentation change",
            "goal": "Verify the existing documentation change.",
            "owned_paths": ["docs/contract.md"],
            "acceptance_criteria": ["focused verification passes"],
            "test_expectations": ["pytest tests/docs -q"],
            "metadata": {
                "verification_only": True,
                "prior_changed_files": ["docs/contract.md"],
                "estimated_writes": 0,
            },
        },
        parent_plan={"summary": "Verify prior documentation work."},
    )

    assert plan["implementation_pressure"]["required"] is False
    assert plan["implementation_pressure"]["verification_only"] is True
    assert plan["implementation_pressure"]["prior_changed_files"] == ["docs/contract.md"]
    assert plan["worker_effort_budget"]["estimated_writes"] == 0


def test_worker_team_task_plan_guides_deferred_parent_slice_validation():
    plan = worker_team_task_plan(
        {
            "id": "team-task-1",
            "sequence": 1,
            "title": "Monthly Invoice Generation",
            "goal": "Implement monthly invoice generation.",
            "owned_paths": ["billing_platform"],
            "acceptance_criteria": ["monthly invoices are deterministic"],
            "test_expectations": ["python -m pytest specs"],
            "metadata": {"validation_scope": "deferred_parent", "estimated_writes": 2},
        },
        parent_plan=None,
    )

    budget = plan["worker_effort_budget"]
    assert budget["validation_scope"] == "deferred_parent"
    assert any("broad parent suite fails on behavior outside this slice" in rule for rule in budget["rules"])


def test_worker_team_task_plan_includes_validation_contract():
    plan = worker_team_task_plan(
        {
            "id": "team-task-1",
            "sequence": 1,
            "title": "Invoice subtotal",
            "goal": "Implement subscription subtotal behavior.",
            "owned_paths": ["billing_platform"],
            "acceptance_criteria": ["invoice subtotal is deterministic"],
            "test_expectations": ["python -m pytest specs"],
            "metadata": {
                "validation_scope": "deferred_parent",
                "estimated_writes": 2,
                "validation_contract": {
                    "schema_version": 1,
                    "primary_validation": ["focused invoice subtotal evidence"],
                    "parent_acceptance_owned": ["invoice subtotal is deterministic"],
                    "parent_validation": ["python -m pytest specs"],
                    "parent_validation_role": "diagnostic_only",
                    "requires_focused_validation": True,
                },
            },
        },
        parent_plan=None,
    )

    contract = plan["worker_effort_budget"]["validation_contract"]
    assert contract["primary_validation"] == ["focused invoice subtotal evidence"]
    assert any("primary feedback loop" in rule for rule in plan["worker_effort_budget"]["rules"])
    assert any("outside validation_contract.parent_acceptance_owned" in rule for rule in plan["worker_effort_budget"]["rules"])


def test_verification_continuation_requires_prior_edit_and_verification_failure():
    task = {
        "metadata": {
            "task_intent": {"deliverable_types": ["docs_change"]},
        },
        "blocker": "Provide passing test evidence before acceptance.",
    }

    assert _needs_verification_continuation(task, ["docs/contract.md"], []) is True
    assert _needs_verification_continuation(task, [], []) is False
    assert _needs_verification_continuation(
        {"metadata": {"task_intent": {"deliverable_types": ["docs_change"]}}, "blocker": "scope unclear"},
        ["docs/contract.md"],
        [],
    ) is False
    assert _needs_verification_continuation(
        {"metadata": {"verification_only": True}, "blocker": "verification evidence is incomplete"},
        ["docs/contract.md"],
        [],
    ) is False


def test_prior_changed_files_follow_continuation_lineage(conn, config):
    original = {
        "id": "original-task",
        "metadata": {"prior_changed_files": ["docs/contract.md"]},
    }
    continuation = {
        "id": "continuation-task",
        "metadata": {"continued_from_worker_team_task_id": "original-task"},
    }

    assert _prior_changed_files(
        conn,
        config,
        continuation,
        {
            original["id"]: original,
            continuation["id"]: continuation,
        },
    ) == ["docs/contract.md"]
    assert _needs_verification_continuation(
        {
            "metadata": {
                "task_intent": {
                    "deliverable_types": [],
                    "requires_code_change": True,
                    "task_kind": "implementation",
                },
            },
            "blocker": "result_contract_error: changed_files missing",
        },
        ["docs/contract.md"],
        [],
    ) is True


def test_worker_team_memory_packet_extracts_accepted_prior_task_evidence(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Parent task")
    worker_team_id = create_worker_team(conn, config, task_id=task_id)
    first_spec = WorkerTeamTaskSpec(
        title="Identify target",
        goal="Find the target module.",
        owned_paths=["pkg"],
        acceptance_criteria=["target module identified"],
        test_expectations=[],
    )
    second_spec = WorkerTeamTaskSpec(
        title="Use target",
        goal="Use accepted Identify target evidence.",
        owned_paths=["pkg"],
        acceptance_criteria=["accepted evidence is used"],
        test_expectations=[],
        dependencies=["Identify target"],
    )
    first_id, second_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=worker_team_id,
        specs=[first_spec, second_spec],
    )
    result_ref = write_artifact(
        conn,
        config,
        "summary",
        {
            "changed_files": [],
            "acceptance_criteria_coverage": ["target file is pkg/module.py"],
            "notes": "Use pkg/module.py for the follow-up slice.",
            "structured_report": {"execution_notes": ["No code changes were needed."]},
        },
        created_by="test",
        project_id=get_task(conn, task_id)["project_id"],
        task_id=task_id,
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=first_id,
        status="succeeded",
        worker_subloop_id=None,
        result_ref=result_ref,
        actor="team_lead",
    )
    current = next(task for task in list_worker_team_tasks(conn, worker_team_id) if task["id"] == second_id)

    packet = worker_team_memory_packet(conn, config, worker_team_id=worker_team_id, current_team_task=current)

    assert packet["accepted_results"][0]["internal_task_id"] == first_id
    assert packet["accepted_results"][0]["result_ref"] == result_ref
    assert "target file is pkg/module.py" in packet["accepted_results"][0]["accepted_facts"]


def test_worker_team_memory_packet_caps_prior_evidence(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Parent task")
    worker_team_id = create_worker_team(conn, config, task_id=task_id)
    specs = [
        WorkerTeamTaskSpec(
            title=f"Accepted slice {index}",
            goal=f"Complete accepted slice {index}.",
            owned_paths=["pkg"],
            acceptance_criteria=[f"slice {index} done"],
            test_expectations=[],
        )
        for index in range(5)
    ]
    specs.append(
        WorkerTeamTaskSpec(
            title="Use accepted evidence",
            goal="Use the accepted facts.",
            owned_paths=["pkg"],
            acceptance_criteria=["accepted evidence is used"],
            test_expectations=[],
        )
    )
    *accepted_ids, current_id = create_worker_team_tasks(conn, config, worker_team_id=worker_team_id, specs=specs)
    long_note = " ".join(["long-detail"] * 80)
    for index, worker_team_task_id in enumerate(accepted_ids):
        result_ref = write_artifact(
            conn,
            config,
            "summary",
            {
                "changed_files": [f"pkg/file_{item}.py" for item in range(12)],
                "acceptance_criteria_coverage": [f"slice {index} done"],
                "notes": long_note,
                "structured_report": {"execution_notes": [long_note]},
            },
            created_by="test",
            project_id=get_task(conn, task_id)["project_id"],
            task_id=task_id,
        )
        complete_worker_team_task(
            conn,
            config,
            worker_team_task_id=worker_team_task_id,
            status="succeeded",
            result_ref=result_ref,
            actor="team_lead",
        )
    current = next(task for task in list_worker_team_tasks(conn, worker_team_id) if task["id"] == current_id)

    packet = worker_team_memory_packet(conn, config, worker_team_id=worker_team_id, current_team_task=current)

    assert len(packet["accepted_results"]) == 3
    assert all(len(result["changed_files"]) == 8 for result in packet["accepted_results"])
    assert all(
        len(fact) <= 300
        for result in packet["accepted_results"]
        for fact in result["accepted_facts"]
    )
    assert any(
        fact.endswith("...")
        for result in packet["accepted_results"]
        for fact in result["accepted_facts"]
    )
