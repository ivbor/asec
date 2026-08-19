from __future__ import annotations

from typing import Any


MAX_WORKER_READ_FILE_REQUESTS = 8
MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS = 16
SCOPED_CONTEXT_RANKED_PATH_LIMIT = 12
SCOPED_CONTEXT_SELECTED_PATH_LIMIT = 24
SCOPED_CONTEXT_SYMBOL_LIMIT = 24
SCOPED_CONTEXT_DEPENDENCY_LIMIT = 24

TOOL_SCHEMA_EXAMPLES: dict[str, dict[str, Any]] = {
    "read_file": {
        "required_arguments": {"path": "asec/tools/executor.py"},
        "optional_arguments": {"start_line": 1, "end_line": 40},
        "notes": ["start_line and end_line are 1-based inclusive positive integers"],
    },
    "list_files": {
        "required_arguments": {},
        "optional_arguments": {"path": "asec"},
    },
    "code_intelligence_query": {
        "required_arguments": {
            "kind": "summary | ranked_paths | selected_paths | ranked_symbols | selected_symbols | dependency_edges | unsupported_paths"
        },
        "optional_arguments": {"path": "asec", "query": "symbol or filename fragment", "limit": 50},
        "notes": [
            "read-only query against the assembled context bundle",
            "does not count against the read_file budget",
            "use this before requesting more raw file reads",
        ],
    },
    "git_status": {
        "required_arguments": {},
        "optional_arguments": {},
    },
    "write_file": {
        "required_arguments": {"path": "asec/example.py", "content": "full replacement file content"},
        "optional_arguments": {},
    },
    "edit_file": {
        "required_arguments": {
            "path": "asec/example.py",
            "old": "exact current text to replace",
            "new": "replacement text",
        },
        "optional_arguments": {},
        "notes": ["do not send instructions; send exact old/new text"],
    },
    "test_command": {
        "required_arguments": {"command": [".venv/bin/python", "-m", "pytest", "tests/test_example.py"]},
        "optional_arguments": {"timeout_seconds": 120},
        "notes": [
            "command must be a non-empty argv list of non-empty strings",
            "omit timeout_seconds for full-repo pytest so the supervisor does not kill the suite early",
            "use the repo_regression_benchmarks coverage timeout_seconds for the coverage benchmark",
        ],
    },
}


def tool_contract_correction(tool_name: str) -> str:
    schema = TOOL_SCHEMA_EXAMPLES.get(tool_name)
    if schema is None:
        return f"Use one of the supported tools: {', '.join(sorted(TOOL_SCHEMA_EXAMPLES))}."
    import json

    return f"Use this {tool_name} argument contract: " + json.dumps(schema, sort_keys=True)
