PROJECT_STATUSES = {
    "initialized",
    "requirements",
    "architecture",
    "planning",
    "executing",
    "reviewing",
    "blocked",
    "delivered",
    "archived",
}

TASK_STATUSES = {
    "planned",
    "blocked",
    "ready",
    "running",
    "needs_review",
    "changes_requested",
    "failed",
    "merged",
    "superseded",
    "cancelled",
}

PERMISSION_CLASSES = {
    "read_only",
    "workspace_write",
    "test_execution",
    "dependency_install",
    "network_access",
    "credential_access",
    "git_branching",
    "git_merge",
    "deployment",
    "destructive",
}

APPROVAL_REQUIRED = {
    "dependency_install",
    "network_access",
    "credential_access",
    "git_branching",
    "git_merge",
    "deployment",
    "browser_automation",
}

DENIED_BY_DEFAULT = {"destructive"}

TOOL_REQUEST_STATUSES = {
    "requested",
    "validated",
    "waiting_for_lock",
    "waiting_for_approval",
    "approved",
    "running",
    "succeeded",
    "failed",
    "cancelled",
    "denied",
}

WORKER_SUBLOOP_STATUSES = {
    "created",
    "running",
    "succeeded",
    "failed",
    "blocked",
    "needs_operator",
}

WORKER_ATTEMPT_STATUSES = {
    "started",
    "submitted",
    "reviewed",
    "retry_requested",
    "succeeded",
    "failed",
    "blocked",
}

SPRINT_WORKER_RUN_STATUSES = {
    "running",
    "completed",
    "failed",
}

WORKER_TEAM_STATUSES = {
    "created",
    "planning",
    "running",
    "succeeded",
    "failed",
    "blocked",
}

WORKER_TEAM_TASK_STATUSES = {
    "pending",
    "running",
    "succeeded",
    "failed",
    "blocked",
    "skipped",
}

REVIEW_VERDICTS = {"approve", "request_changes", "block", "needs_human"}

FAILURE_CATEGORIES = {
    "missing_credentials",
    "unclear_requirements",
    "architecture_conflict",
    "implementation_error",
    "test_failure",
    "tool_failure",
    "scope_too_large",
    "dependency_blocked",
    "context_missing",
    "merge_conflict",
}

RESOLUTION_STRATEGIES = {
    "retry_same_task",
    "reformulate_task",
    "split_task",
    "substitute_task",
    "remove_task",
    "ask_human",
    "request_integration",
}

ARTIFACT_TYPES = {
    "prompt",
    "model_output",
    "tool_request",
    "tool_result",
    "diff",
    "test_log",
    "review_report",
    "failure_report",
    "stub",
    "summary",
    "architecture_decision",
    "prompt_definition",
    "audit_event",
    "approval_record",
    "requirements_history",
    "model_invocation",
    "runtime_log",
    "embedding",
    "context_bundle",
    "worker_plan",
    "worker_result",
    "code_audit_report",
    "post_merge_validation",
    "product_validation_report",
}

PROMPT_STATUSES = {"seed", "draft", "validated", "deprecated"}

ARCHITECTURE_PACKAGE_STATUSES = {
    "draft",
    "under_review",
    "changes_requested",
    "approved",
    "superseded",
    "rejected",
}

ARCHITECTURE_DECISION_STATUSES = {"proposed", "approved", "rejected", "superseded"}

ARCHITECTURE_REVIEW_VERDICTS = {"approve", "request_changes", "block", "needs_human"}

WORKER_RUN_STATUSES = {
    "created",
    "planning",
    "executing",
    "blocked",
    "submitted_for_review",
    "reviewed",
    "accepted",
    "changes_requested",
    "rejected",
}

CODE_AUDIT_TRIGGER_STATUSES = {"pending", "claimed", "completed", "cancelled"}

CODE_AUDIT_VERDICTS = {
    "no_action_needed",
    "findings",
    "follow_up_recommended",
    "blocked",
}

CODE_AUDIT_ACCEPTED_RUN_THRESHOLD = 3
CODE_AUDIT_CHANGED_FILE_THRESHOLD = 10

MERGE_READINESS_STATUSES = {
    "pending",
    "ready",
    "blocked",
    "needs_reconciliation",
    "waiver_required",
    "superseded",
}

PHASE7_FAILURE_CLASSES = {
    "unclear_requirements",
    "architecture_conflict",
    "implementation_error",
    "test_failure",
    "tool_failure",
    "scope_too_large",
    "dependency_blocked",
    "ownership_violation",
    "merge_conflict",
    "post_merge_regression",
    "operator_escalation",
}

PHASE7_FAILURE_SOURCE_TYPES = {
    "worker",
    "tool",
    "test",
    "review",
    "merge",
    "post_merge",
    "operator",
}

PHASE7_FAILURE_SEVERITIES = {"low", "medium", "high", "blocking"}

PHASE7_RECOMMENDED_ACTIONS = {
    "retry",
    "split",
    "reformulate",
    "substitute",
    "remove",
    "ask_human",
    "create_reconciliation_task",
    "block",
}

POST_MERGE_VALIDATION_STATUSES = {
    "passed",
    "failed",
    "blocked",
}

WORKFLOW_GATE_TYPES = {
    "requirements_approval",
    "architecture_review",
    "architecture_clarification",
    "sprint_approval",
    "sprint_clarification",
    "worker_review",
    "worker_team_review",
    "tool_approval",
}

WORKFLOW_GATE_STATUSES = {"open", "resolved", "cancelled"}
