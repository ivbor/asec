import json

from asec.monitoring.artifacts import read_artifact
from asec.worker.result_control import enforce_result_control
from asec.worker.validation_obligations import evaluate_validation_obligations
from asec.worker.worker_execution import _prior_changed_files_from_metadata
from tests.worker.test_worker_execution import (
    EditingClient,
    ToolRequestClient,
    _copy_worker_prompt,
    execute_worker_task,
)
from tests.worker.test_workers import create_ready_task_with_context


def test_validation_obligation_matches_equivalent_shell_quoting():
    obligations, failures = evaluate_validation_obligations(
        obligations=[
            {
                "id": "VO1",
                "acceptance_id": "AC1",
                "acceptance_criterion": "profile behavior works",
                "verifiers": ["python -m pytest specs -k 'profile or core'"],
            }
        ],
        reported_obligations=[],
        acceptance_coverage=["profile behavior works"],
        tests_run=["python -m pytest specs -k profile or core"],
        test_status="passed",
    )

    assert failures == []
    assert obligations[0]["status"] == "satisfied"


def test_deferred_parent_retry_inherits_changed_files_as_lineage_evidence():
    assert _prior_changed_files_from_metadata(
        {
            "validation_scope": "deferred_parent",
            "prior_changed_files": ["profile_store/__main__.py"],
        }
    ) == ["profile_store/__main__.py"]


def test_deferred_parent_implementation_defers_parent_obligations(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "deliverables": [
                    {
                        "id": "D1",
                        "type": "code_change",
                        "description": "Implement the first dependent slice.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [{"type": "changed_file", "ref": "pkg/module.py", "status": "passed"}],
                    }
                ],
            }
        }
    )
    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(config.root, {"pkg/module.py": "def run():\n    return 'updated'\n"}, content=content),
        plan={
            "mode": "worker_team_internal_task",
            "team_task": {
                "id": "team-task-1",
                "sequence": 1,
                "title": "First dependent slice",
                "goal": "Implement the first dependent slice.",
                "owned_paths": ["pkg"],
                "acceptance_criteria": ["worker module is updated"],
                "test_expectations": ["pytest tests/test_worker_execution.py"],
                "metadata": {"validation_scope": "deferred_parent"},
            },
        },
        metadata={"validation_scope": "deferred_parent"},
        enforce_tool_loop=False,
    )

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["validation_obligations"] == []
    assert not any("validation obligation" in failure for failure in result.failures)


def test_execute_worker_task_blocks_satisfied_file_change_deliverable_without_changed_files(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["coverage tooling was updated"],
                "deliverables": [
                    {
                        "id": "D1",
                        "type": "tooling_change",
                        "description": "Add coverage command wiring.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [
                            {"type": "test_result", "ref": "pytest tests/test_worker_execution.py", "status": "passed"}
                        ],
                    }
                ],
                "notes": "Claimed a tooling change without making one.",
            }
        }
    )
    client = EditingClient(config.root, {}, content=content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    assert result.changed_files == []
    assert any("result_contract_error" in failure for failure in result.failures)
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "blocked"
    assert payload["deliverables"][0]["status"] == "unsatisfied"
    assert payload["deliverables"][0]["evidence"][-1]["type"] == "result_contract"


def test_execute_worker_task_requires_matching_changed_file_evidence_for_file_change_deliverable(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is updated"],
                "deliverables": [
                    {
                        "id": "D1",
                        "type": "code_change",
                        "description": "Update worker module behavior.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [
                            {"type": "test_result", "ref": "pytest tests/test_worker_execution.py", "status": "passed"}
                        ],
                    }
                ],
                "notes": "Implementation completed but omitted changed_file evidence.",
            }
        }
    )
    client = EditingClient(
        config.root,
        {"pkg/module.py": "def run():\n    return 'updated'\n"},
        content=content,
    )
    plan = {
        "mode": "worker_team_internal_task",
        "team_task": {
            "id": "team-task-1",
            "sequence": 1,
            "title": "Update worker module",
            "goal": "Update only the worker module behavior.",
            "owned_paths": ["pkg"],
            "acceptance_criteria": ["worker module is updated"],
            "test_expectations": ["pytest tests/test_worker_execution.py"],
            "metadata": {},
        },
        "worker_effort_budget": {
            "validation_contract": {
                "schema_version": 1,
                "primary_validation": ["pytest tests/test_worker_execution.py"],
                "parent_acceptance_owned": ["worker module is updated"],
                "parent_validation": [],
                "parent_validation_role": "diagnostic_only",
                "requires_focused_validation": True,
            }
        },
    }

    result = execute_worker_task(conn, config, task_id=task_id, client=client, plan=plan, enforce_tool_loop=False)

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == [
        "result_contract_error: deliverable D1 claimed satisfied code_change "
        "without changed_file evidence matching recorded changed files"
    ]
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "blocked"
    assert payload["deliverables"][0]["status"] == "unsatisfied"


def test_execute_worker_task_clips_acceptance_coverage_outside_task_contract(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["unassigned parent behavior works"],
                "deliverables": [
                    {
                        "id": "D1",
                        "type": "code_change",
                        "description": "Update worker module behavior.",
                        "required": True,
                        "status": "satisfied",
                        "evidence": [
                            {"type": "changed_file", "ref": "pkg/module.py", "status": "passed"},
                            {
                                "type": "test_result",
                                "ref": "pytest tests/test_worker_execution.py",
                                "status": "passed",
                            },
                        ],
                    }
                ],
                "notes": "Changed the assigned file but claimed the wrong acceptance criterion.",
            }
        }
    )
    client = EditingClient(
        config.root,
        {"pkg/module.py": "def run():\n    return 'updated'\n"},
        content=content,
    )
    plan = {
        "mode": "worker_team_internal_task",
        "team_task": {
            "id": "team-task-1",
            "sequence": 1,
            "title": "Update worker module",
            "goal": "Update only the worker module behavior.",
            "owned_paths": ["pkg"],
            "acceptance_criteria": ["worker module is updated"],
            "test_expectations": ["pytest tests/test_worker_execution.py"],
            "metadata": {},
        },
        "worker_effort_budget": {
            "validation_contract": {
                "schema_version": 1,
                "primary_validation": ["pytest tests/test_worker_execution.py"],
                "parent_acceptance_owned": ["worker module is updated"],
                "parent_validation": [],
                "parent_validation_role": "diagnostic_only",
                "requires_focused_validation": True,
            }
        },
    }

    result = execute_worker_task(conn, config, task_id=task_id, client=client, plan=plan, enforce_tool_loop=False)

    assert not any("acceptance coverage outside assigned task criteria" in failure for failure in result.failures)
    payload = json.loads(read_artifact(config, conn.execute("SELECT content_ref FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()[0]))
    assert payload["acceptance_criteria_coverage"] == ["Pending review: worker module is updated"]
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "passed"
    assert payload["acceptance_criteria_coverage"] == ["Pending review: worker module is updated"]


def test_result_control_allows_no_change_verification_with_prior_lineage_changes():
    controlled = enforce_result_control(
        changed_files=["pkg/previous_repair.py"],
        current_changed_files=[],
        deliverables=[
            {
                "id": "verification",
                "type": "no_change_decision",
                "required": True,
                "status": "satisfied",
                "evidence": [{"type": "test_result", "ref": "pytest pkg", "status": "passed"}],
            }
        ],
        reported_acceptance_coverage=[],
        allowed_acceptance_criteria=[],
    )

    assert controlled.failures == []
    assert controlled.deliverables[0]["status"] == "satisfied"


def test_execute_worker_task_preserves_structured_report_details(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_plan": {
                "risks": ["Model-call helper changes can affect replay and live modes."],
                "deferred": ["Architecture drift checks wait for clean dogfood iterations."],
            },
            "maintainability_readability_review": {
                "file_placement_rationale": ["Model-call helpers stay under tests/model_calls."],
                "single_use_helpers_reviewed": ["No new single-use helper was introduced."],
            },
            "execution_notes": [
                "Domain-layout test exceptions are currently embedded inline.",
                "Worker-review replay records need schema-aligned maintainability fields.",
            ],
            "worker_result": {
                "tests_run": ["pytest tests/model_calls/test_worker_review_model_calls.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["reported bounded improvements"],
                "notes": "Analysis-only synthesis completed.",
                "findings": ["Worker result artifact dropped detailed synthesis notes."],
                "recommendations": ["Persist structured report details in worker result artifacts."],
                "follow_up_recommendations": [
                    {
                        "title": "Strengthen worker result reporting",
                        "owned_paths": ["asec/worker", "tests/worker"],
                    }
                ],
                "deferred_themes": ["Architecture drift review", "Benchmarking"],
                "unresolved_questions": ["Should full transcripts remain ignored artifacts only?"],
            },
        }
    )
    client = EditingClient(config.root, {}, content=content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    structured = payload["structured_report"]
    assert structured["execution_notes"] == [
        "Domain-layout test exceptions are currently embedded inline.",
        "Worker-review replay records need schema-aligned maintainability fields.",
    ]
    assert structured["maintainability_readability_review"]["file_placement_rationale"] == [
        "Model-call helpers stay under tests/model_calls."
    ]
    assert structured["plan_deferred"] == ["Architecture drift checks wait for clean dogfood iterations."]
    assert structured["worker_findings"] == ["Worker result artifact dropped detailed synthesis notes."]
    assert structured["worker_recommendations"] == [
        "Persist structured report details in worker result artifacts."
    ]
    assert structured["follow_up_recommendations"][0]["title"] == "Strengthen worker result reporting"
    assert structured["deferred_themes"] == ["Architecture drift review", "Benchmarking"]
    assert structured["unresolved_questions"] == ["Should full transcripts remain ignored artifacts only?"]


def test_execute_worker_task_allows_no_change_when_worker_reports_passing_evidence(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module is already updated"],
                "notes": "Existing implementation already satisfies the task.",
            }
        }
    )
    client = EditingClient(config.root, {}, content=content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    assert result.changed_files == []
    assert result.failures == []
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "passed"
    assert payload["failures"] == []


def test_execute_worker_task_allows_no_change_selection_result(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["selected a bounded extraction target"],
                "notes": "Selection-only slice complete; no code changed.",
            }
        }
    )
    client = ToolRequestClient(content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client)

    assert result.changed_files == []
    assert result.failures == []
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "not_run"
    assert payload["acceptance_criteria_coverage"] == ["selected a bounded extraction target"]


def test_execute_worker_task_preserves_structured_blocker_report(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    blocker_report = {
        "blocker_type": "broken_tool",
        "blocked_on": "edit_file returned an invalid patch error",
        "evidence": ["tool trace reported patch parse failure"],
        "why_worker_cannot_continue": "The worker cannot complete the edit through approved tools.",
        "recommended_repair": "Repair the edit tool patch parser.",
        "suggested_task_candidate": {
            "title": "Repair edit tool patch parsing",
            "goal": "Allow worker edit requests to apply valid patches.",
            "owner_role": "platform",
            "owned_paths": ["asec/tools"],
            "acceptance_criteria": ["edit tool accepts valid patch requests"],
            "test_expectations": ["pytest tests/test_tools.py"],
            "dependencies": [],
            "required_capabilities": [],
            "risk_notes": ["tool repair affects worker execution"],
        },
    }
    content = json.dumps(
        {
            "worker_result": {
                "tests_run": [],
                "test_status": "blocked",
                "failures": ["edit tool patch parser failed"],
                "acceptance_criteria_coverage": [],
                "notes": "Blocked by a broken approved tool.",
                "blocker_report": blocker_report,
            }
        }
    )
    client = EditingClient(config.root, {}, content=content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["test_status"] == "blocked"
    assert payload["blocker_report"] == blocker_report


def test_execute_worker_task_allows_blocker_report_without_tool_requests(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    blocker_report = {
        "blocker_type": "missing_owned_path",
        "blocked_on": "asec/worker_blockers.py",
        "evidence": ["task owned_paths omit the required new module"],
        "why_worker_cannot_continue": "The worker cannot create the focused module inside the task boundary.",
        "recommended_repair": "Add the focused module path to owned_paths.",
        "suggested_task_candidate": {
            "title": "Add focused worker blocker module",
            "goal": "Move worker blocker conversion into a focused module.",
            "owner_role": "platform",
            "owned_paths": ["asec/workers.py", "asec/worker_blockers.py", "tests/test_workers.py"],
            "acceptance_criteria": ["blocker conversion lives in the focused module"],
            "test_expectations": ["pytest tests/test_workers.py"],
            "dependencies": [],
            "required_capabilities": ["filesystem_write", "pytest"],
            "risk_notes": ["preserve existing behavior"],
        },
    }
    content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "blocked",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "Blocked by missing owned path.",
                "blocker_report": blocker_report,
            },
        }
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=ToolRequestClient(content))

    assert "worker output did not include supervised tool requests" not in result.failures
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["blocker_report"] == blocker_report
    assert "worker output did not include supervised tool requests" not in payload["failures"]


def test_execute_worker_task_ignores_empty_placeholder_blocker_report(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": ["pytest tests/test_worker_execution.py"],
                "test_status": "passed",
                "failures": [],
                "acceptance_criteria_coverage": ["worker module already satisfies criteria"],
                "notes": "Verified no changes needed.",
                "blocker_report": {
                    "blocker_type": "",
                    "blocked_on": "",
                    "evidence": [],
                    "why_worker_cannot_continue": "",
                    "recommended_repair": "",
                    "suggested_task_candidate": {
                        "title": "",
                        "goal": "",
                        "owner_role": "",
                        "owned_paths": [],
                        "acceptance_criteria": [],
                        "test_expectations": [],
                        "dependencies": [],
                        "required_capabilities": [],
                        "risk_notes": [],
                    },
                },
            },
        }
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=ToolRequestClient(content))

    assert result.failures == []
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["blocker_report"] is None


def test_execute_worker_task_reports_out_of_scope_changes(conn, config):
    _copy_worker_prompt(config)
    _, task_id, _ = create_ready_task_with_context(conn, config)
    client = EditingClient(
        config.root,
        {
            "pkg/module.py": "def run():\n    return 'updated'\n",
            "docs/rogue.md": "# Out of scope\n",
        },
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=client, enforce_tool_loop=False)

    assert result.changed_files == ["pkg/module.py"]
    assert result.out_of_scope_changes == ["docs/rogue.md"]
    assert result.failures == ["worker modified paths outside task ownership: docs/rogue.md"]

    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (result.result_ref,)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["failures"] == ["worker modified paths outside task ownership: docs/rogue.md"]
