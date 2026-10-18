from __future__ import annotations

from collections.abc import Mapping

from asec.application import AsecApplication
from asec.interfaces.mcp.types import McpToolSpec
from asec.interfaces.mcp.utils import (
    mapping,
    object_schema,
    optional_str,
    required_str,
    string_list,
    string_list_or_default,
)
from asec.ports import TaskImplementationSpec
from asec.ports.contracts import JsonObject, JsonValue


def project_task_tools(app: AsecApplication) -> dict[str, McpToolSpec]:
    return {
        "asec.projects.get": McpToolSpec(
            name="asec.projects.get",
            description="Fetch one ASEC project by id without generic table access.",
            input_schema=object_schema({"project_id": "string"}, required=["project_id"]),
            handler=lambda args: {"project": app.fetch_state("projects", required_str(args, "project_id"))},
        ),
        "asec.projects.list": McpToolSpec(
            name="asec.projects.list",
            description="List ASEC projects without generic table access.",
            input_schema=object_schema({}, required=[]),
            handler=lambda args: {"projects": app.ports.state.fetch_many("projects")},
        ),
        "asec.tasks.get": McpToolSpec(
            name="asec.tasks.get",
            description="Fetch one ASEC task by id without generic table access.",
            input_schema=object_schema({"task_id": "string"}, required=["task_id"]),
            handler=lambda args: {"task": app.fetch_state("tasks", required_str(args, "task_id"))},
        ),
        "asec.tasks.list": McpToolSpec(
            name="asec.tasks.list",
            description="List ASEC tasks with optional project and status filters without generic table access.",
            input_schema=object_schema({"project_id": "string", "status": "string"}, required=[]),
            handler=lambda args: {
                "tasks": app.ports.state.fetch_many(
                    "tasks",
                    filters={
                        name: value
                        for name in ("project_id", "status")
                        if (value := optional_str(args, name)) is not None
                    },
                )
            },
        ),
        "asec.tasks.create_implementation": McpToolSpec(
            name="asec.tasks.create_implementation",
            description="Create a supervised implementation task through the task capability boundary.",
            input_schema=object_schema(
                {
                    "project_id": "string",
                    "title": "string",
                    "goal": "string",
                    "owned_paths": "array",
                    "acceptance_criteria": "array",
                    "owner_role": "string",
                    "allowed_tools": "array",
                    "required_capabilities": "array",
                    "test_expectations": "array",
                    "source_artifact_id": "string",
                    "metadata": "object",
                    "actor": "string",
                },
                required=["project_id", "title", "goal"],
            ),
            handler=lambda args: _create_implementation_task(app, args),
        ),
    }


def _create_implementation_task(app: AsecApplication, args: Mapping[str, JsonValue]) -> JsonObject:
    task_id = app.create_implementation_task(
        TaskImplementationSpec(
            project_id=required_str(args, "project_id"),
            title=required_str(args, "title"),
            goal=required_str(args, "goal"),
            owned_paths=string_list_or_default(args.get("owned_paths"), ["asec"]),
            acceptance_criteria=string_list_or_default(args.get("acceptance_criteria"), ["Implementation is complete and tested."]),
            owner_role=optional_str(args, "owner_role") or "tooling_engineer",
            allowed_tools=string_list(args.get("allowed_tools")),
            required_capabilities=string_list(args.get("required_capabilities")),
            test_expectations=string_list(args.get("test_expectations")),
            source_artifact_id=optional_str(args, "source_artifact_id"),
            metadata=mapping(args.get("metadata")),
        ),
        actor=optional_str(args, "actor") or "operator",
    )
    return {"task_id": task_id}
