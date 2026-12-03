from __future__ import annotations

from asec.application import AsecApplication
from asec.decision_graph import Choice
from asec.interfaces.mcp.types import McpToolSpec
from asec.interfaces.mcp.utils import object_schema, optional_int, required_str
from asec.interfaces.mcp.utils import optional_str
from asec.model_clients.codex_cli import CodexCliClient


def case_tools(app: AsecApplication) -> dict[str, McpToolSpec]:
    if app.ports.cases is None:
        return {}
    return {
        "asec.cases.get_projection": McpToolSpec(
            name="asec.cases.get_projection",
            description="Read the serial decision-graph projection for one task case.",
            input_schema=object_schema({"task_id": "string"}, required=["task_id"]),
            handler=lambda args: {"case": app.get_case_projection(required_str(args, "task_id"))},
        ),
        "asec.cases.validate_choice": McpToolSpec(
            name="asec.cases.validate_choice",
            description="Validate a proposed serial case choice without executing it.",
            input_schema=object_schema({"task_id": "string", "choice_id": "string", "reason": "string"}, required=["task_id", "choice_id"]),
            handler=lambda args: {"validation": app.validate_case_choice(
                task_id=required_str(args, "task_id"), choice_id=required_str(args, "choice_id"),
                reason=optional_str(args, "reason") or "",
            )},
        ),
        "asec.cases.stop": McpToolSpec(
            name="asec.cases.stop",
            description="Record an explicit operator stop for a serial task case.",
            input_schema=object_schema({"task_id": "string", "reason": "string", "actor": "string"}, required=["task_id", "reason"]),
            handler=lambda args: app.stop_case(
                task_id=required_str(args, "task_id"), reason=required_str(args, "reason"),
                actor=optional_str(args, "actor") or "operator",
            ),
        ),
        "asec.cases.step": McpToolSpec(
            name="asec.cases.step",
            description="Execute exactly one validated serial case choice. Implement and repair require an explicit Codex model.",
            input_schema=object_schema(
                {"task_id": "string", "choice": "string", "model": "string", "model_timeout_seconds": "number", "max_tool_rounds": "integer"},
                required=["task_id", "choice"],
            ),
            handler=lambda args: _step_case(app, args),
        ),
    }


async def _step_case(app: AsecApplication, args: dict[str, object]) -> dict[str, object]:
    try:
        choice = Choice(required_str(args, "choice"))
    except ValueError as exc:
        raise ValueError("choice is not supported") from exc
    model = optional_str(args, "model")
    if choice in {Choice.IMPLEMENT, Choice.REPAIR} and model is None:
        raise ValueError("model is required for implement and repair")
    timeout_seconds = optional_int(args, "model_timeout_seconds") or 300
    max_tool_rounds = optional_int(args, "max_tool_rounds") or 3
    if timeout_seconds < 1:
        raise ValueError("model_timeout_seconds must be at least 1")
    if max_tool_rounds < 1:
        raise ValueError("max_tool_rounds must be at least 1")
    client = CodexCliClient(model=model, timeout_seconds=timeout_seconds) if model else None
    return await app.execute_case_choice(
        task_id=required_str(args, "task_id"),
        choice_id=choice.value,
        client=client,
        max_tool_rounds=max_tool_rounds,
    )
