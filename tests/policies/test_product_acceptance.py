from asec.policies import evaluate_product_acceptance
from asec.worker.task_intent import task_intent_metadata


def implementation_task():
    return {
        "metadata": {
            "task_intent": task_intent_metadata(
                task_kind="implementation",
                deliverable_types=["code_change"],
                estimated_writes=1,
                requires_code_change=True,
                allows_no_change=False,
                requires_discovery=True,
                scope_kind="implementation_slice",
            )
        }
    }


def test_product_acceptance_flags_false_success_for_implementation_without_changes():
    acceptance = evaluate_product_acceptance(
        task=implementation_task(),
        result={
            "changed_files": [],
            "failures": [],
            "test_status": "passed",
            "acceptance_criteria_coverage": [],
        },
        node_status="accepted",
    )

    assert acceptance.status == "false_success"
    assert "without recorded code changes" in acceptance.reason


def test_product_acceptance_accepts_structured_blocker_as_actionable_not_success():
    acceptance = evaluate_product_acceptance(
        task=implementation_task(),
        result={
            "changed_files": [],
            "failures": [],
            "test_status": "blocked",
            "blocker_report": {"kind": "missing_requirement", "summary": "Need target format"},
        },
        node_status="blocked",
    )

    assert acceptance.status == "blocked_with_actionable_reason"


def test_product_acceptance_completes_when_changes_and_verification_are_present():
    acceptance = evaluate_product_acceptance(
        task=implementation_task(),
        result={
            "changed_files": ["asec/example.py"],
            "failures": [],
            "test_status": "passed",
            "tests_run": ["pytest tests/example.py"],
            "acceptance_criteria_coverage": ["example behavior covered"],
        },
        node_status="accepted",
    )

    assert acceptance.status == "completed"
    assert "changed_file:asec/example.py" in acceptance.evidence
