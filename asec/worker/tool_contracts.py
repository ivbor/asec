from __future__ import annotations

from typing import Any


MAX_WORKER_READ_FILE_REQUESTS = 8
MAX_SERIAL_WORKER_READ_FILE_REQUESTS = 16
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
    "frontend_plan": {
        "required_arguments": {
            "plan_name": "pixel-perfect-analysis | pixel-perfect-validation | pixel-perfect-workflow"
        },
        "optional_arguments": {
            "route": "/",
            "viewports": [375, 768, 1200, 1920],
            "figma_refs": ["figma frame/node reference or fixture image reference"],
            "artifacts": [
                {"kind": "browser_screenshot", "viewport": 375, "path": "artifacts/browser-375.png"},
                {"kind": "diff_image", "viewport": 375, "path": "artifacts/diff-375.png"},
                {"kind": "overlay_image", "viewport": 375, "path": "artifacts/overlay-375.png"},
                {"kind": "metrics_json", "viewport": 375, "path": "artifacts/metrics-375.json"},
            ],
            "images": [
                {"kind": "reference_image", "viewport": 375, "path": "artifacts/reference-375.png"},
                {"kind": "heatmap_image", "viewport": 375, "path": "artifacts/heatmap-375.png"},
            ],
            "baseline_metrics": {"375": {"meanDelta": 1.2, "heightDelta": 0}},
        },
        "notes": [
            "use for frontend pixel-perfect analysis, workflow, or validation planning before browser_automation",
            "does not edit files or run browser checks; it returns required inputs, missing artifacts, and next tools",
            "images are optional visual artifact references with kind, optional viewport, and path or ref",
            "use browser_automation after frontend_plan when the route and required dependency evidence are ready",
        ],
    },
    "browser_automation": {
        "required_arguments": {"route": "/", "viewports": [375, 768, 1200, 1920]},
        "optional_arguments": {
            "dependencies": [
                {
                    "name": "local_server",
                    "status": "available",
                    "provider": "local_process_server | container_runtime",
                    "details": "server URL or startup evidence",
                },
                {
                    "name": "browser_automation_runtime",
                    "status": "available",
                    "provider": "playwright | browser_fixture",
                },
                {
                    "name": "container_runtime",
                    "status": "not_required | available",
                    "provider": "docker",
                },
            ],
            "images": [
                {"kind": "browser_screenshot", "viewport": 375, "path": "artifacts/browser-375.png"},
                {"kind": "diff_image", "viewport": 375, "path": "artifacts/diff-375.png"},
                {"kind": "heatmap_image", "viewport": 375, "path": "artifacts/heatmap-375.png"},
                {"kind": "overlay_image", "viewport": 375, "path": "artifacts/overlay-375.png"},
            ],
            "observations": [
                {
                    "viewport": 375,
                    "nonblank": True,
                    "mean_delta": 1.2,
                    "overlap_count": 0,
                    "top_diffs": [
                        {
                            "label": "pipeline stage row",
                            "box": {"x": 0, "y": 120, "width": 375, "height": 90},
                            "mean_delta": 4.0,
                            "max_delta": 24.0,
                            "area_ratio": 0.08,
                            "severity": 35.0,
                        }
                    ],
                    "artifacts": ["browser_screenshot", "diff_image", "heatmap_image", "overlay_image", "metrics_json"],
                }
            ]
        },
        "notes": [
            "available for frontend GUI validation but requires operator approval before execution",
            "for GUI/browser validation, request browser_automation instead of creating ad hoc Playwright, Puppeteer, Selenium, screenshot, or pixel-diff scripts through test_command or file edits",
            "report dependency evidence through dependencies; do not claim local server, container, or browser runtime readiness without supervised tool evidence or an operator-approved fixture",
            "dependency status must be available, unavailable, not_required, inferred, approval_required, approved, or not_reported; use not_reported instead of unknown",
            "images are optional visual artifact references with kind, optional viewport, and path or ref",
            "observations are produced by an approved browser runner or supplied fixture",
            "top_diffs should contain the hottest heatmap regions so reviewers can locate visual mismatches",
        ],
    },
    "visual_analysis": {
        "required_arguments": {
            "images": [
                {"kind": "reference_image", "viewport": 375, "path": "artifacts/reference-375.png"},
                {"kind": "browser_screenshot", "viewport": 375, "path": "artifacts/browser-375.png"},
                {"kind": "heatmap_image", "viewport": 375, "path": "artifacts/heatmap-375.png"},
            ]
        },
        "optional_arguments": {
            "route": "/",
            "viewports": [375, 1200],
            "focus": "layout | spacing | color | typography | regression",
            "component_hints": ["pipeline stage row", "toolbar"],
            "baseline_metrics": {"375": {"meanDelta": 1.2}},
            "observations": [
                {
                    "viewport": 375,
                    "nonblank": True,
                    "mean_delta": 1.2,
                    "overlap_count": 0,
                    "top_diffs": [
                        {
                            "label": "pipeline stage row",
                            "box": {"x": 0, "y": 120, "width": 375, "height": 90},
                            "mean_delta": 4.0,
                            "max_delta": 24.0,
                            "area_ratio": 0.08,
                            "severity": 35.0,
                        }
                    ],
                    "artifacts": ["browser_screenshot", "diff_image", "heatmap_image", "overlay_image", "metrics_json"],
                }
            ],
        },
        "notes": [
            (
                "use after browser_automation or supplied visual fixtures to turn images, heatmaps, overlays, "
                "and top_diffs into repair guidance"
            ),
            "does not run a browser and does not edit files; it interprets existing visual evidence",
            "use visual_analysis before edit_file when fixing frontend from reference images or screenshots",
        ],
    },
}


def tool_contract_correction(tool_name: str) -> str:
    schema = TOOL_SCHEMA_EXAMPLES.get(tool_name)
    if schema is None:
        return f"Use one of the supported tools: {', '.join(sorted(TOOL_SCHEMA_EXAMPLES))}."
    import json

    return f"Use this {tool_name} argument contract: " + json.dumps(schema, sort_keys=True)
