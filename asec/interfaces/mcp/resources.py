from __future__ import annotations

import json

from asec.interfaces.mcp.types import McpResourceSpec


def default_resources() -> dict[str, McpResourceSpec]:
    resources = [
        McpResourceSpec(
            uri="asec://instructions/worker/v1",
            name="ASEC worker instructions v1",
            mime_type="text/markdown",
            text=(
                "# ASEC Worker Instructions v1\n\n"
                "Use ASEC tools through their declared schemas. Read scoped context before editing, "
                "request path expansion when assigned ownership is too narrow, and return concrete "
                "evidence for changed files, verification commands, blockers, and follow-up work. "
                "Do not treat approval to implement a tool as approval to execute privileged actions."
            ),
        ),
        McpResourceSpec(
            uri="asec://instructions/external-agent/v1",
            name="ASEC external agent instructions v1",
            mime_type="text/markdown",
            text=(
                "# ASEC External Agent Instructions v1\n\n"
                "Treat ASEC as the source of truth for project state, approvals, artifacts, locks, "
                "and supervised tool execution. Inspect state and artifacts before proposing work. "
                "When a needed capability is missing, create a tool-gap proposal instead of inventing "
                "an unmanaged tool path. Approval to implement a tool only creates supervised work; "
                "it does not approve privileged execution. Use portable bundles for inspection or "
                "handoff, and validate bundles before assuming they are restorable."
            ),
        ),
        McpResourceSpec(
            uri="asec://schemas/tool-result/v1",
            name="ASEC tool result schema v1",
            mime_type="application/json",
            text=json.dumps(
                {
                    "$schema": "https://json-schema.org/draft/2020-12/schema",
                    "title": "ASEC Tool Result",
                    "type": "object",
                    "required": ["exit_code", "stdout", "stderr", "error_class", "metadata"],
                    "properties": {
                        "exit_code": {"type": "integer"},
                        "stdout": {"type": "string"},
                        "stderr": {"type": "string"},
                        "error_class": {"type": "string"},
                        "metadata": {"type": "object"},
                    },
                    "additionalProperties": False,
                },
                sort_keys=True,
            ),
        ),
    ]
    return {resource.uri: resource for resource in resources}
