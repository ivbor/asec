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
    "git_merge",
    "deployment",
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
}

PROMPT_STATUSES = {"seed", "draft", "validated", "deprecated"}

