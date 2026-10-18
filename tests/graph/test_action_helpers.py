from asec.graph.main.action_helpers import failed_action, skipped_action


def test_failed_action_includes_operational_escalation():
    action = failed_action("tool.run", "tool_request", "req-1", ValueError("permission denied: pytest specs"))

    escalation = action.metadata["escalation"]
    assert action.status == "failed"
    assert escalation["status"] == "blocked"
    assert escalation["reason_code"] == "operator_permission_required"
    assert escalation["repair_path"]


def test_skipped_action_includes_state_repair_escalation():
    action = skipped_action("task.ready", "task", "task-1", ValueError("dependency mismatch"))

    escalation = action.metadata["escalation"]
    assert action.status == "skipped"
    assert action.metadata["gate"] == "operator_or_readiness"
    assert escalation["reason_code"] == "state_precondition_failed"
    assert escalation["recommended_action"] == "repair_workflow_state_or_requeue"
