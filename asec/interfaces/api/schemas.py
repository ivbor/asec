from __future__ import annotations

from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ApiParameter:
    name: str
    location: str
    required: bool
    schema: dict[str, Any]

    def to_openapi(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "in": self.location,
            "required": self.required,
            "schema": self.schema,
        }


def object_schema(required: list[str] | None = None, properties: dict[str, Any] | None = None) -> dict[str, Any]:
    schema: dict[str, Any] = {
        "type": "object",
        "additionalProperties": True,
        "properties": properties or {},
    }
    if required:
        schema["required"] = required
    return schema


STRING_LIST = {"type": "array", "items": {"type": "string"}}
STRING = {"type": "string"}
INTEGER = {"type": "integer"}
BOOLEAN = {"type": "boolean"}


def array_of(schema: dict[str, Any]) -> dict[str, Any]:
    return {"type": "array", "items": schema}


EXECUTION_PROPERTIES = {
    "project_id": STRING,
    "actor": STRING,
    "dispatch_workers": BOOLEAN,
    "execute_planning_models": BOOLEAN,
    "model_sandbox": {"type": "string", "enum": ["read-only", "workspace-write", "danger-full-access"]},
    "model": STRING,
    "model_timeout_seconds": {"type": "number", "exclusiveMinimum": 0},
    "no_worktree_isolation": BOOLEAN,
    "max_workers": INTEGER,
    "max_tool_rounds": INTEGER,
    "allow_direct_edits": BOOLEAN,
    "async_worker_dispatch": BOOLEAN,
    "background_async_worker_dispatch": BOOLEAN,
}


RUN_PROPERTIES = {
    **EXECUTION_PROPERTIES,
    "max_ticks": {"type": "integer", "minimum": 1},
    "interval_seconds": {"type": "number", "exclusiveMinimum": 0},
}

RUN_DRAIN_PROPERTIES = {
    "project_id": STRING,
    "limit": {"type": "integer", "minimum": 1, "maximum": 50},
    "max_ticks": {"type": "integer", "minimum": 1},
}


PROJECT_CREATE_PROPERTIES = {
    "name": STRING,
    "description": STRING,
    "repo_path": STRING,
    "owner": STRING,
    "project_kind": {"type": "string", "enum": ["implementation", "product_validation"]},
}


TASK_CREATE_PROPERTIES = {
    "project_id": STRING,
    "title": STRING,
    "goal": STRING,
    "owner_role": STRING,
    "owned_paths": STRING_LIST,
    "acceptance_criteria": STRING_LIST,
    "required_capabilities": STRING_LIST,
    "test_expectations": STRING_LIST,
}

TOOL_GAP_PROPOSAL_PROPERTIES = {
    "schema_version": INTEGER,
    "status": STRING,
    "project_id": STRING,
    "task_id": STRING,
    "tool_name": STRING,
    "reason": STRING,
    "capabilities": STRING_LIST,
    "risk_notes": STRING_LIST,
    "required_operator_decision": STRING,
    "approval_id": STRING,
    "approval_artifact_id": STRING,
    "implementation_task_id": STRING,
    "rejection_reason": STRING,
}

TOOL_GAP_RECORD_PROPERTIES = {
    "id": STRING,
    "project_id": STRING,
    "task_id": STRING,
    "tool_name": STRING,
    "status": STRING,
    "reason": STRING,
    "capabilities": STRING_LIST,
    "risk_notes": STRING_LIST,
    "required_operator_decision": STRING,
    "approval_id": STRING,
    "approval_artifact_id": STRING,
    "implementation_task_id": STRING,
    "rejection_reason": STRING,
    "created_at": STRING,
    "updated_at": STRING,
}

TOOL_GAP_PROPOSE_PROPERTIES = {
    "project_id": STRING,
    "task_id": STRING,
    "tool_name": STRING,
    "reason": STRING,
    "capabilities": STRING_LIST,
    "risk_notes": STRING_LIST,
}

TOOL_GAP_APPROVE_PROPERTIES = {
    "actor": STRING,
    "approved_by": STRING,
    "reason": STRING,
    "owned_paths": STRING_LIST,
    "acceptance_criteria": STRING_LIST,
    "test_expectations": STRING_LIST,
}

TOOL_GAP_REJECT_PROPERTIES = {
    "actor": STRING,
    "rejected_by": STRING,
    "reason": STRING,
}

TOOL_GAP_IMPLEMENTED_PROPERTIES = {
    "actor": STRING,
    "implemented_by": STRING,
    "implementation_task_id": STRING,
    "notes": STRING,
}

TOOL_GAP_ENABLE_PROPERTIES = {
    "actor": STRING,
    "enabled_by": STRING,
    "reason": STRING,
}

TOOL_GAP_DISABLE_PROPERTIES = {
    "actor": STRING,
    "disabled_by": STRING,
    "reason": STRING,
}

CUSTOM_TOOL_CAPABILITY_PROPERTIES = {
    "id": STRING,
    "project_id": STRING,
    "capability_id": STRING,
    "proposal_artifact_id": STRING,
    "tool_name": STRING,
    "lifecycle_status": STRING,
    "entry_point": STRING,
    "input_schema_ref": STRING,
    "output_schema_ref": STRING,
    "implementation_task_id": STRING,
    "implementation_version": STRING,
    "provenance": object_schema(),
    "compatibility": object_schema(),
    "disable_reason": STRING,
    "execution_approval_status": STRING,
    "created_at": STRING,
    "updated_at": STRING,
}

CUSTOM_TOOL_CAPABILITY_UPDATE_PROPERTIES = {
    "actor": STRING,
    "updated_by": STRING,
    "entry_point": STRING,
    "input_schema_ref": STRING,
    "output_schema_ref": STRING,
    "implementation_version": STRING,
    "compatibility": object_schema(),
    "disable_reason": STRING,
}


REQUIREMENTS_UPDATE_PROPERTIES = {
    field: STRING_LIST
    for field in [
        "target_users",
        "core_workflows",
        "data_model_expectations",
        "integrations",
        "confirmed_requirements",
        "assumptions",
        "open_questions",
        "acceptance_criteria",
        "non_functional_requirements",
        "out_of_scope",
    ]
}

REQUIREMENTS_RESPONSE_PROPERTIES = {
    "project_id": STRING,
    **REQUIREMENTS_UPDATE_PROPERTIES,
    "summary": STRING,
    "approval_status": STRING,
    "approved_by": STRING,
    "approved_at": STRING,
    "rejected_by": STRING,
    "rejected_at": STRING,
}


ARCHITECTURE_PACKAGE_PROPERTIES = {
    "project_id": STRING,
    "summary": STRING,
    "stack_direction": STRING,
    "data_model_direction": STRING,
    "api_boundaries": STRING_LIST,
    "testing_strategy": STRING,
    "security_assumptions": STRING_LIST,
    "requirements_history_id": STRING,
    "deployment_assumptions": STRING_LIST,
    "observability_assumptions": STRING_LIST,
    "integration_list": STRING_LIST,
}

ARCHITECTURE_PACKAGE_RESPONSE_PROPERTIES = {
    "id": STRING,
    **ARCHITECTURE_PACKAGE_PROPERTIES,
    "status": STRING,
    "approved_by": STRING,
    "approved_at": STRING,
    "created_at": STRING,
    "updated_at": STRING,
}


ARCHITECTURE_DECISION_PROPERTIES = {
    "project_id": STRING,
    "title": STRING,
    "context": STRING,
    "decision": STRING,
    "consequences": STRING,
    "alternatives_considered": STRING_LIST,
    "owner": STRING,
    "status": STRING,
    "supersedes": STRING,
}

ARCHITECTURE_DECISION_RESPONSE_PROPERTIES = {
    "id": STRING,
    **ARCHITECTURE_DECISION_PROPERTIES,
    "created_at": STRING,
}


ARCHITECTURE_ACTION_PROPERTIES = {
    "actor": STRING,
    "reason": STRING,
}


REVIEW_CREATE_PROPERTIES = {
    "reviewer_role": STRING,
    "verdict": STRING,
    "findings": STRING_LIST,
    "required_changes": STRING_LIST,
    "risks": STRING_LIST,
    "actor": STRING,
}

ARCHITECTURE_REVIEW_RESPONSE_PROPERTIES = {
    "id": STRING,
    "architecture_package_id": STRING,
    "reviewer_role": STRING,
    "verdict": STRING,
    "findings": STRING_LIST,
    "required_changes": STRING_LIST,
    "risks": STRING_LIST,
    "created_at": STRING,
}


BOUNDARY_CREATE_PROPERTIES = {
    "name": STRING,
    "responsibilities": STRING_LIST,
    "owned_paths": STRING_LIST,
    "interfaces": STRING_LIST,
    "dependencies": STRING_LIST,
    "risks": STRING_LIST,
    "actor": STRING,
}

TEAM_BOUNDARY_RESPONSE_PROPERTIES = {
    "id": STRING,
    "architecture_package_id": STRING,
    "name": STRING,
    "responsibilities": STRING_LIST,
    "owned_paths": STRING_LIST,
    "interfaces": STRING_LIST,
    "dependencies": STRING_LIST,
    "risks": STRING_LIST,
    "created_at": STRING,
}

ARCHITECTURE_REVISION_RESPONSE_PROPERTIES = {
    "id": STRING,
    "architecture_package_id": STRING,
    "project_id": STRING,
    "version": INTEGER,
    "supersedes_package_id": STRING,
    "requirements_history_id": STRING,
    "approval_id": STRING,
    "created_at": STRING,
}

PAGINATION_SCHEMA = object_schema(["limit", "offset"], {"limit": INTEGER, "offset": INTEGER})

TASK_INSPECTION_TASK_PROPERTIES = {
    "id": STRING,
    "project_id": STRING,
    "sprint_id": STRING,
    "title": STRING,
    "goal": STRING,
    "owner_role": STRING,
    "status": STRING,
    "dependencies": STRING_LIST,
    "owned_paths": STRING_LIST,
    "allowed_tools": STRING_LIST,
    "required_capabilities": STRING_LIST,
    "context_bundle_id": STRING,
    "acceptance_criteria": STRING_LIST,
    "test_expectations": STRING_LIST,
    "max_attempts": INTEGER,
    "attempt_count": INTEGER,
    "created_at": STRING,
    "updated_at": STRING,
}

QUEUE_TASK_SCHEMA = object_schema(
    ["id", "project_id", "title", "status", "owner_role", "has_context", "updated_at", "created_at"],
    {
        "id": STRING,
        "project_id": STRING,
        "sprint_id": STRING,
        "title": STRING,
        "status": STRING,
        "owner_role": STRING,
        "has_context": BOOLEAN,
        "updated_at": STRING,
        "created_at": STRING,
    },
)

QUEUE_WORKER_RUN_SCHEMA = object_schema(
    ["id", "task_id", "project_id", "task_title", "status", "review_policy_outcome"],
    {
        "id": STRING,
        "task_id": STRING,
        "project_id": STRING,
        "task_title": STRING,
        "status": STRING,
        "result_ref": STRING,
        "review_verdict": STRING,
        "review_policy_outcome": object_schema(),
        "started_at": STRING,
        "submitted_at": STRING,
        "completed_at": STRING,
    },
)

QUEUE_WORKER_TEAM_REVIEW_SCHEMA = object_schema(
    ["id", "task_id", "project_id", "task_title", "status"],
    {
        "id": STRING,
        "task_id": STRING,
        "project_id": STRING,
        "task_title": STRING,
        "status": STRING,
        "completed_at": STRING,
        "recommended_action": STRING,
        "policy_outcome": object_schema(),
        "last_decision": STRING,
    },
)

QUEUE_ASYNC_DISPATCH_JOB_SCHEMA = object_schema(
    ["id", "status", "created_at", "metadata"],
    {
        "id": STRING,
        "project_id": STRING,
        "status": STRING,
        "sprint_worker_run_id": STRING,
        "error": STRING,
        "created_at": STRING,
        "started_at": STRING,
        "completed_at": STRING,
        "metadata": object_schema(),
    },
)

WORKFLOW_GATE_SCHEMA = object_schema(
    ["id", "project_id", "gate_type", "source", "target_type", "target_id", "status", "owner", "reason", "allowed_actions", "created_at", "updated_at"],
    {
        "id": STRING,
        "project_id": STRING,
        "task_id": STRING,
        "gate_type": STRING,
        "source": STRING,
        "source_id": STRING,
        "target_type": STRING,
        "target_id": STRING,
        "status": STRING,
        "owner": STRING,
        "reason": STRING,
        "allowed_actions": STRING_LIST,
        "recommended_action": STRING,
        "metadata": object_schema(),
        "created_at": STRING,
        "updated_at": STRING,
        "resolved_at": STRING,
        "resolved_by": STRING,
        "resolution": STRING,
    },
)

WORKER_TEAM_SCHEMA = object_schema(
    ["id", "task_id", "project_id", "status", "team_lead_role", "max_internal_tasks", "started_by", "started_at", "metadata"],
    {
        "id": STRING,
        "task_id": STRING,
        "project_id": STRING,
        "status": STRING,
        "team_lead_role": STRING,
        "max_internal_tasks": INTEGER,
        "started_by": STRING,
        "started_at": STRING,
        "completed_at": STRING,
        "metadata": object_schema(),
    },
)

WORKER_TEAM_TASK_SCHEMA = object_schema(
    [
        "id",
        "worker_team_id",
        "task_id",
        "project_id",
        "sequence",
        "title",
        "goal",
        "status",
        "owned_paths",
        "acceptance_criteria",
        "test_expectations",
        "dependencies",
        "assigned_role",
        "metadata",
    ],
    {
        "id": STRING,
        "worker_team_id": STRING,
        "task_id": STRING,
        "project_id": STRING,
        "sequence": INTEGER,
        "title": STRING,
        "goal": STRING,
        "status": STRING,
        "owned_paths": STRING_LIST,
        "acceptance_criteria": STRING_LIST,
        "test_expectations": STRING_LIST,
        "dependencies": STRING_LIST,
        "assigned_role": STRING,
        "worker_subloop_id": STRING,
        "result_ref": STRING,
        "blocker": STRING,
        "started_at": STRING,
        "completed_at": STRING,
        "metadata": object_schema(),
    },
)


def request_schema_for(command: tuple[str, ...]) -> dict[str, Any] | None:
    schemas = {
        ("project", "create"): object_schema(["name", "description"], PROJECT_CREATE_PROPERTIES),
        ("task", "create"): object_schema(
            ["project_id", "title", "goal", "owner_role", "owned_paths", "acceptance_criteria"],
            TASK_CREATE_PROPERTIES,
        ),
        ("task", "transition"): object_schema(["status"], {"status": STRING}),
        ("task", "replace-scope"): object_schema(["owned_paths"], {"owned_paths": STRING_LIST, "actor": STRING}),
        ("requirements", "update"): object_schema(properties=REQUIREMENTS_UPDATE_PROPERTIES),
        ("server", "tick"): object_schema(properties=EXECUTION_PROPERTIES),
        ("server", "run"): object_schema(["max_ticks"], RUN_PROPERTIES),
        ("architecture", "package", "create"): object_schema(
            ["project_id", "summary", "stack_direction", "data_model_direction", "api_boundaries", "testing_strategy", "security_assumptions"],
            ARCHITECTURE_PACKAGE_PROPERTIES,
        ),
        ("architecture", "package", "approve"): object_schema(properties=ARCHITECTURE_ACTION_PROPERTIES),
        ("architecture", "package", "request-revision"): object_schema(properties=ARCHITECTURE_ACTION_PROPERTIES),
        ("architecture", "package", "approve-for-sprint"): object_schema(properties=ARCHITECTURE_ACTION_PROPERTIES),
        ("architecture", "adr", "create"): object_schema(
            ["project_id", "title", "context", "decision", "consequences", "alternatives_considered"],
            ARCHITECTURE_DECISION_PROPERTIES,
        ),
        ("architecture", "adr", "status"): object_schema(["status"], {"status": STRING}),
        ("architecture", "review", "create"): object_schema(["reviewer_role", "verdict"], REVIEW_CREATE_PROPERTIES),
        ("architecture", "boundary", "create"): object_schema(
            ["name", "responsibilities", "owned_paths", "interfaces"],
            BOUNDARY_CREATE_PROPERTIES,
        ),
        ("server", "async-job", "retry"): object_schema(properties={"actor": STRING}),
        ("server", "async-job", "abandon"): object_schema(["reason"], {"reason": STRING, "actor": STRING}),
        ("server", "async-job", "recover"): object_schema(["reason"], {"reason": STRING, "actor": STRING}),
        ("tool-gap", "propose"): object_schema(
            ["project_id", "tool_name", "reason"],
            {**TOOL_GAP_PROPOSE_PROPERTIES, "actor": STRING},
        ),
        ("tool-gap", "approve"): object_schema(properties={**TOOL_GAP_APPROVE_PROPERTIES, "actor": STRING}),
        ("tool-gap", "reject"): object_schema(["reason"], {**TOOL_GAP_REJECT_PROPERTIES, "actor": STRING}),
        ("tool-gap", "mark-implemented"): object_schema(properties={**TOOL_GAP_IMPLEMENTED_PROPERTIES, "actor": STRING}),
        ("tool-gap", "enable"): object_schema(properties={**TOOL_GAP_ENABLE_PROPERTIES, "actor": STRING}),
        ("tool-gap", "disable"): object_schema(properties={**TOOL_GAP_DISABLE_PROPERTIES, "actor": STRING}),
        ("tool-gap", "registry", "update"): object_schema(properties=CUSTOM_TOOL_CAPABILITY_UPDATE_PROPERTIES),
    }
    return schemas.get(command, object_schema())


def query_parameters_for(command: tuple[str, ...]) -> tuple[ApiParameter, ...]:
    parameters = {
        ("server", "status"): (
            ApiParameter("project_id", "query", False, STRING),
        ),
        ("server", "async-jobs"): (
            ApiParameter("project_id", "query", False, STRING),
            ApiParameter("status", "query", False, {"type": "string", "enum": ["queued", "running", "completed", "failed", "abandoned"]}),
        ),
        ("architecture", "package", "list"): (
            ApiParameter("project_id", "query", False, STRING),
        ),
        ("architecture", "package", "latest"): (
            ApiParameter("project_id", "query", True, STRING),
        ),
        ("architecture", "adr", "list"): (
            ApiParameter("project_id", "query", False, STRING),
        ),
        ("tool-gap", "list"): (
            ApiParameter("project_id", "query", False, STRING),
            ApiParameter("status", "query", False, STRING),
            ApiParameter("actor", "query", False, STRING),
        ),
        ("tool-gap", "show"): (
            ApiParameter("actor", "query", False, STRING),
        ),
        ("tool-gap", "registry", "list"): (
            ApiParameter("project_id", "query", False, STRING),
            ApiParameter("tool_name", "query", False, STRING),
            ApiParameter("lifecycle_status", "query", False, STRING),
            ApiParameter("actor", "query", False, STRING),
        ),
        ("tool-gap", "registry", "show"): (
            ApiParameter("actor", "query", False, STRING),
        ),
    }
    return parameters.get(command, ())


def run_job_request_schema() -> dict[str, Any]:
    return object_schema(properties=RUN_PROPERTIES)


def run_job_schema() -> dict[str, Any]:
    return object_schema(
        ["id", "status", "request", "created_at", "updated_at"],
        {
            "id": STRING,
            "status": {"type": "string", "enum": ["queued", "running", "completed", "failed", "cancelled"]},
            "request": object_schema(properties=RUN_PROPERTIES),
            "results": array_of(object_schema()),
            "error": STRING,
            "created_at": STRING,
            "updated_at": STRING,
        },
    )


def id_response_schema(field_name: str) -> dict[str, Any]:
    return object_schema([field_name], {field_name: STRING})


def array_response_schema(field_name: str) -> dict[str, Any]:
    return object_schema([field_name], {field_name: array_of(object_schema())})


def health_response_schema() -> dict[str, Any]:
    return object_schema(["status"], {"status": STRING})


def a2a_agent_card_schema() -> dict[str, Any]:
    return object_schema(
        ["name", "description", "url", "version", "protocolVersion", "capabilities", "defaultInputModes", "defaultOutputModes", "skills"],
        {
            "name": STRING,
            "description": STRING,
            "url": STRING,
            "version": STRING,
            "protocolVersion": STRING,
            "preferredTransport": STRING,
            "capabilities": object_schema(),
            "defaultInputModes": STRING_LIST,
            "defaultOutputModes": STRING_LIST,
            "skills": array_of(object_schema()),
        },
    )


def a2a_task_schema() -> dict[str, Any]:
    return object_schema(
        ["id", "contextId", "status", "kind"],
        {
            "id": STRING,
            "contextId": STRING,
            "status": object_schema(["state"], {"state": STRING, "timestamp": STRING, "message": object_schema()}),
            "history": array_of(object_schema()),
            "artifacts": array_of(object_schema()),
            "metadata": object_schema(),
            "kind": STRING,
        },
    )


def a2a_task_list_schema() -> dict[str, Any]:
    return object_schema(["tasks"], {"tasks": array_of(a2a_task_schema())})


def a2a_task_events_schema() -> dict[str, Any]:
    return object_schema(["taskId", "events"], {"taskId": STRING, "events": array_of(object_schema())})


def a2a_push_notification_list_schema() -> dict[str, Any]:
    return object_schema(["pushNotifications"], {"pushNotifications": array_of(object_schema())})


def a2a_json_rpc_response_schema() -> dict[str, Any]:
    return object_schema(properties={"jsonrpc": STRING, "id": {}, "result": object_schema(), "error": object_schema()})


def parity_response_schema() -> dict[str, Any]:
    return object_schema(
        ["public_cli", "public_exceptions", "debug_cli"],
        {
            "public_cli": array_of(
                object_schema(
                    ["command", "route"],
                    {"command": STRING_LIST, "route": STRING},
                )
            ),
            "public_exceptions": array_of(
                object_schema(
                    ["command", "reason"],
                    {"command": STRING_LIST, "reason": STRING},
                )
            ),
            "debug_cli": object_schema(
                ["endpoint", "argv"],
                {"endpoint": STRING, "argv": STRING},
            ),
        },
    )


def requirements_response_schema() -> dict[str, Any]:
    return object_schema(
        [
            "project_id",
            "target_users",
            "core_workflows",
            "data_model_expectations",
            "integrations",
            "confirmed_requirements",
            "assumptions",
            "open_questions",
            "acceptance_criteria",
            "non_functional_requirements",
            "out_of_scope",
            "approval_status",
        ],
        REQUIREMENTS_RESPONSE_PROPERTIES,
    )


def architecture_package_response_schema() -> dict[str, Any]:
    return object_schema(
        [
            "id",
            "project_id",
            "status",
            "summary",
            "stack_direction",
            "data_model_direction",
            "api_boundaries",
            "testing_strategy",
            "security_assumptions",
            "created_at",
            "updated_at",
        ],
        ARCHITECTURE_PACKAGE_RESPONSE_PROPERTIES,
    )


def architecture_decision_response_schema() -> dict[str, Any]:
    return object_schema(
        [
            "id",
            "project_id",
            "title",
            "context",
            "decision",
            "consequences",
            "alternatives_considered",
            "status",
            "created_at",
        ],
        ARCHITECTURE_DECISION_RESPONSE_PROPERTIES,
    )


def architecture_review_response_schema() -> dict[str, Any]:
    return object_schema(
        ["id", "architecture_package_id", "reviewer_role", "verdict", "findings", "required_changes", "risks", "created_at"],
        ARCHITECTURE_REVIEW_RESPONSE_PROPERTIES,
    )


def team_boundary_response_schema() -> dict[str, Any]:
    return object_schema(
        ["id", "architecture_package_id", "name", "responsibilities", "owned_paths", "interfaces", "dependencies", "risks", "created_at"],
        TEAM_BOUNDARY_RESPONSE_PROPERTIES,
    )


def architecture_revision_response_schema() -> dict[str, Any]:
    return object_schema(
        ["id", "architecture_package_id", "project_id", "version", "approval_id", "created_at"],
        ARCHITECTURE_REVISION_RESPONSE_PROPERTIES,
    )


def tool_gap_proposal_schema() -> dict[str, Any]:
    return object_schema(
        ["schema_version", "status", "project_id", "tool_name", "reason", "capabilities", "risk_notes", "required_operator_decision"],
        TOOL_GAP_PROPOSAL_PROPERTIES,
    )


def tool_gap_record_schema() -> dict[str, Any]:
    return object_schema(
        ["id", "project_id", "tool_name", "status", "reason", "capabilities", "risk_notes", "required_operator_decision", "created_at", "updated_at"],
        TOOL_GAP_RECORD_PROPERTIES,
    )


def tool_gap_propose_response_schema() -> dict[str, Any]:
    return object_schema(
        ["artifact_id", "proposal", "duplicate"],
        {"artifact_id": STRING, "proposal": tool_gap_proposal_schema(), "duplicate": BOOLEAN},
    )


def tool_gap_list_response_schema() -> dict[str, Any]:
    return object_schema(["proposals"], {"proposals": array_of(tool_gap_record_schema())})


def tool_gap_show_response_schema() -> dict[str, Any]:
    return object_schema(["record", "proposal"], {"record": tool_gap_record_schema(), "proposal": tool_gap_proposal_schema()})


def tool_gap_approval_response_schema() -> dict[str, Any]:
    return object_schema(
        ["approval_id", "approval_artifact_id", "task_id", "proposal"],
        {
            "approval_id": STRING,
            "approval_artifact_id": STRING,
            "task_id": STRING,
            "proposal": tool_gap_proposal_schema(),
            "idempotent": BOOLEAN,
        },
    )


def tool_gap_reject_response_schema() -> dict[str, Any]:
    return object_schema(
        ["approval_id", "approval_artifact_id", "proposal"],
        {"approval_id": STRING, "approval_artifact_id": STRING, "proposal": tool_gap_proposal_schema()},
    )


def tool_gap_record_response_schema() -> dict[str, Any]:
    return object_schema(["record"], {"record": tool_gap_record_schema()})


def custom_tool_capability_schema() -> dict[str, Any]:
    return object_schema(
        [
            "id",
            "project_id",
            "capability_id",
            "proposal_artifact_id",
            "tool_name",
            "lifecycle_status",
            "implementation_version",
            "provenance",
            "compatibility",
            "execution_approval_status",
            "created_at",
            "updated_at",
        ],
        CUSTOM_TOOL_CAPABILITY_PROPERTIES,
    )


def custom_tool_capability_list_response_schema() -> dict[str, Any]:
    return object_schema(["custom_tools"], {"custom_tools": array_of(custom_tool_capability_schema())})


def custom_tool_capability_response_schema() -> dict[str, Any]:
    return object_schema(["custom_tool"], {"custom_tool": custom_tool_capability_schema()})


def pagination_schema() -> dict[str, Any]:
    return PAGINATION_SCHEMA


def queue_response_schema() -> dict[str, Any]:
    return object_schema(
        ["status", "tasks", "worker_runs", "worker_team_reviews", "async_dispatch_jobs", "workflow_gates", "pagination"],
        {
            "status": object_schema(),
            "tasks": array_of(QUEUE_TASK_SCHEMA),
            "worker_runs": array_of(QUEUE_WORKER_RUN_SCHEMA),
            "worker_team_reviews": array_of(QUEUE_WORKER_TEAM_REVIEW_SCHEMA),
            "async_dispatch_jobs": array_of(QUEUE_ASYNC_DISPATCH_JOB_SCHEMA),
            "workflow_gates": array_of(WORKFLOW_GATE_SCHEMA),
            "pagination": pagination_schema(),
        },
    )


def evidence_response_schema() -> dict[str, Any]:
    return object_schema(
        ["traces", "runtime_logs", "artifacts", "accepted_change_costs", "pagination"],
        {
            "traces": array_of(object_schema()),
            "runtime_logs": array_of(object_schema()),
            "artifacts": array_of(artifact_response_schema()),
            "accepted_change_costs": array_of(object_schema()),
            "pagination": pagination_schema(),
        },
    )


def graph_response_schema() -> dict[str, Any]:
    graph_node = object_schema(
        ["id", "label", "kind", "child_graphs", "request_count", "request_summaries"],
        {
            "id": STRING,
            "label": STRING,
            "kind": STRING,
            "child_graphs": STRING_LIST,
            "request_count": INTEGER,
            "request_summaries": STRING_LIST,
        },
    )
    graph_edge = object_schema(
        ["id", "source", "target", "request_count"],
        {"id": STRING, "source": STRING, "target": STRING, "request_count": INTEGER},
    )
    request_marker = object_schema(
        ["node", "summary", "count", "edge"],
        {"node": STRING, "summary": STRING, "count": INTEGER, "edge": STRING},
    )
    return object_schema(
        ["graph", "requests"],
        {
            "graph": object_schema(
                ["name", "start_node", "nodes", "edges"],
                {
                    "name": STRING,
                    "start_node": STRING,
                    "nodes": array_of(graph_node),
                    "edges": array_of(graph_edge),
                },
            ),
            "requests": array_of(request_marker),
        },
    )


def benchmark_response_schema() -> dict[str, Any]:
    return object_schema(
        ["worker_runs", "accepted_changes", "measurement"],
        {
            "project_id": STRING,
            "worker_runs": object_schema(["total", "by_status"], {"total": INTEGER, "by_status": object_schema()}),
            "accepted_changes": object_schema(
                [
                    "accepted_runs",
                    "code_changes",
                    "no_code_change_or_missing_evidence",
                    "total_tokens",
                    "model_calls",
                    "tool_executions",
                    "diff_lines_added",
                    "diff_lines_deleted",
                    "model_tokens_by_phase",
                ],
                {
                    "accepted_runs": INTEGER,
                    "code_changes": INTEGER,
                    "no_code_change_or_missing_evidence": INTEGER,
                    "total_tokens": INTEGER,
                    "model_calls": INTEGER,
                    "tool_executions": INTEGER,
                    "diff_lines_added": INTEGER,
                    "diff_lines_deleted": INTEGER,
                    "model_tokens_by_phase": object_schema(),
                    "average_time_to_accept_ms": INTEGER,
                },
            ),
            "measurement": object_schema(
                ["source", "status", "benchmark_history"],
                {"source": STRING, "status": STRING, "benchmark_history": STRING},
            ),
        },
    )


def task_inspection_response_schema() -> dict[str, Any]:
    task = object_schema(
        [
            "id",
            "project_id",
            "title",
            "goal",
            "owner_role",
            "status",
            "dependencies",
            "owned_paths",
            "allowed_tools",
            "required_capabilities",
            "acceptance_criteria",
            "test_expectations",
            "max_attempts",
            "attempt_count",
            "created_at",
            "updated_at",
        ],
        TASK_INSPECTION_TASK_PROPERTIES,
    )
    return object_schema(["task", "worker_teams"], {"task": task, "worker_teams": array_of(worker_team_inspection_response_schema())})


def worker_team_inspection_response_schema() -> dict[str, Any]:
    return object_schema(["team", "tasks"], {"team": WORKER_TEAM_SCHEMA, "tasks": array_of(WORKER_TEAM_TASK_SCHEMA)})


def artifact_response_schema() -> dict[str, Any]:
    return object_schema(
        ["id", "artifact_type", "content_ref", "content_hash", "created_by", "created_at"],
        {
            "id": STRING,
            "project_id": STRING,
            "task_id": STRING,
            "artifact_type": STRING,
            "content_ref": STRING,
            "content_hash": STRING,
            "created_by": STRING,
            "created_at": STRING,
        },
    )


def artifact_inspection_response_schema() -> dict[str, Any]:
    properties = {
        **artifact_response_schema()["properties"],
        "content_available": BOOLEAN,
        "content_unavailable_reason": STRING,
        "preview": STRING,
        "preview_truncated": BOOLEAN,
    }
    return object_schema(
        ["id", "artifact_type", "content_ref", "content_hash", "created_by", "created_at", "content_available"],
        properties,
    )


def trace_inspection_response_schema() -> dict[str, Any]:
    return object_schema(
        ["id", "event_type", "actor", "source", "summary", "created_at", "metadata"],
        {
            "id": STRING,
            "event_type": STRING,
            "graph_run_id": STRING,
            "subgraph_run_id": STRING,
            "node_run_id": STRING,
            "project_id": STRING,
            "task_id": STRING,
            "worker_run_id": STRING,
            "model_invocation_id": STRING,
            "tool_execution_id": STRING,
            "lock_id": STRING,
            "actor": STRING,
            "source": STRING,
            "summary": STRING,
            "target_type": STRING,
            "target_id": STRING,
            "status": STRING,
            "metadata": object_schema(),
            "created_at": STRING,
        },
    )


def run_response_schema() -> dict[str, Any]:
    return object_schema(["run"], {"run": run_job_schema()})


def run_drain_response_schema() -> dict[str, Any]:
    return object_schema(
        ["executed", "failed"],
        {
            "executed": array_of(run_job_schema()),
            "failed": array_of(object_schema(["run_id", "error"], {"run_id": STRING, "error": STRING})),
        },
    )


def debug_cli_response_schema() -> dict[str, Any]:
    return object_schema(
        ["argv", "exit_code", "stdout", "stderr"],
        {
            "argv": STRING_LIST,
            "exit_code": INTEGER,
            "stdout": STRING,
            "stderr": STRING,
        },
    )


def error_response_schema() -> dict[str, Any]:
    return object_schema(
        ["error"],
        {
            "error": object_schema(
                ["code", "message"],
                {
                    "code": STRING,
                    "message": STRING,
                },
            )
        },
    )


def response_schema_for(command: tuple[str, ...]) -> dict[str, Any]:
    schemas = {
        ("init",): object_schema(["state_dir", "initialized"], {"state_dir": STRING, "initialized": BOOLEAN}),
        ("project", "create"): id_response_schema("project_id"),
        ("project", "list"): array_response_schema("projects"),
        ("task", "create"): id_response_schema("task_id"),
        ("task", "show"): object_schema(["task"], {"task": object_schema()}),
        ("task", "transition"): object_schema(["task_id", "from", "to"], {"task_id": STRING, "from": STRING, "to": STRING}),
        ("task", "replace-scope"): object_schema(["task_id", "owned_paths"], {"task_id": STRING, "owned_paths": STRING_LIST}),
        ("requirements", "show"): requirements_response_schema(),
        ("requirements", "update"): requirements_response_schema(),
        ("requirements", "check"): object_schema(
            ["complete", "missing", "approval_status"],
            {"complete": BOOLEAN, "missing": STRING_LIST, "approval_status": STRING},
        ),
        ("requirements", "summarize"): object_schema(["project_id", "summary"], {"project_id": STRING, "summary": STRING}),
        ("requirements", "approve"): requirements_response_schema(),
        ("requirements", "reject"): requirements_response_schema(),
        ("requirements", "history"): object_schema(["history"], {"history": array_of(object_schema())}),
        ("server", "status"): object_schema(
            ["status"],
            {"status": object_schema()},
        ),
        ("server", "async-jobs"): array_response_schema("async_dispatch_jobs"),
        ("server", "async-job", "retry"): object_schema(properties={"job_id": STRING, "status": STRING}),
        ("server", "async-job", "abandon"): object_schema(properties={"job_id": STRING, "status": STRING}),
        ("server", "async-job", "recover"): object_schema(properties={"job_id": STRING, "status": STRING}),
        ("server", "run"): object_schema(properties={"ticks": INTEGER, "results": array_of(object_schema())}),
        ("server", "tick"): object_schema(["result"], {"result": object_schema()}),
        ("architecture", "package", "list"): object_schema(["packages"], {"packages": array_of(architecture_package_response_schema())}),
        ("architecture", "package", "create"): id_response_schema("package_id"),
        ("architecture", "package", "latest"): architecture_package_response_schema(),
        ("architecture", "package", "show"): architecture_package_response_schema(),
        ("architecture", "package", "approve"): object_schema(["package_id", "changed", "action"], {"package_id": STRING, "changed": BOOLEAN, "action": STRING}),
        ("architecture", "package", "request-revision"): object_schema(["package_id", "changed", "action"], {"package_id": STRING, "changed": BOOLEAN, "action": STRING}),
        ("architecture", "package", "approve-for-sprint"): object_schema(properties={"revision_id": STRING, "approval_id": STRING}),
        ("architecture", "adr", "create"): id_response_schema("decision_id"),
        ("architecture", "adr", "list"): object_schema(["decisions"], {"decisions": array_of(architecture_decision_response_schema())}),
        ("architecture", "adr", "show"): architecture_decision_response_schema(),
        ("architecture", "adr", "status"): object_schema(["decision_id", "status", "changed"], {"decision_id": STRING, "status": STRING, "changed": BOOLEAN}),
        ("architecture", "review", "create"): id_response_schema("review_id"),
        ("architecture", "review", "list"): object_schema(["reviews"], {"reviews": array_of(architecture_review_response_schema())}),
        ("architecture", "boundary", "create"): id_response_schema("boundary_id"),
        ("architecture", "boundary", "list"): object_schema(["boundaries"], {"boundaries": array_of(team_boundary_response_schema())}),
        ("tool-gap", "propose"): tool_gap_propose_response_schema(),
        ("tool-gap", "list"): tool_gap_list_response_schema(),
        ("tool-gap", "show"): tool_gap_show_response_schema(),
        ("tool-gap", "approve"): tool_gap_approval_response_schema(),
        ("tool-gap", "reject"): tool_gap_reject_response_schema(),
        ("tool-gap", "mark-implemented"): tool_gap_record_response_schema(),
        ("tool-gap", "enable"): tool_gap_record_response_schema(),
        ("tool-gap", "disable"): tool_gap_record_response_schema(),
        ("tool-gap", "registry", "list"): custom_tool_capability_list_response_schema(),
        ("tool-gap", "registry", "show"): custom_tool_capability_response_schema(),
        ("tool-gap", "registry", "update"): custom_tool_capability_response_schema(),
    }
    return schemas.get(command, object_schema())


def path_parameters(path: str) -> tuple[ApiParameter, ...]:
    return tuple(
        ApiParameter(part[1:-1], "path", True, STRING)
        for part in path.split("/")
        if part.startswith("<") and part.endswith(">")
    )
