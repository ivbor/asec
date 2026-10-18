import json

from asec.worker.execution_results import ToolTrace
from asec.worker.prompting import build_worker_execution_prompt


def test_worker_prompt_compacts_long_test_command_traces():
    long_stdout = "\n".join(
        [
            "============================= test session starts ==============================",
            "FAILED specs/test_expense.py::test_balances - AssertionError: wrong balance",
            *(f"line {index}: verbose pytest output" for index in range(300)),
            "E       AssertionError: wrong balance",
        ]
    )

    prompt = build_worker_execution_prompt(
        task={
            "id": "task-1",
            "title": "Fix balances",
            "goal": "Fix balances.",
            "owned_paths": ["expense_splitter"],
            "acceptance_criteria": ["balances pass"],
            "test_expectations": ["python -m pytest specs"],
            "metadata": {},
        },
        context_bundle={},
        plan=None,
        enforce_tool_loop=True,
        repo_regression_benchmarks={},
        path_expansion_state={},
        tool_traces=[
            ToolTrace(
                request_id="tool-1",
                tool_name="test_command",
                arguments={"command": ["python", "-m", "pytest", "specs"]},
                working_directory=".",
                status="failed",
                exit_code=1,
                summary="pytest failed",
                stdout=long_stdout,
                stderr="",
                error_class="command_failed",
            )
        ],
    )

    trace = json.loads(prompt)["tool_loop"]["tool_traces"][0]
    assert trace["output_compacted"] is True
    assert trace["full_output_ref"] == "tool-1"
    assert "FAILED specs/test_expense.py::test_balances" in trace["stdout"]
    assert len(trace["stdout"]) < len(long_stdout)


def test_worker_prompt_routes_frontend_validation_through_browser_automation_policy():
    prompt = build_worker_execution_prompt(
        task={
            "id": "task-1",
            "title": "Validate GUI",
            "goal": "Validate the local GUI in a browser.",
            "owned_paths": ["asec/interfaces/gui"],
            "acceptance_criteria": ["browser validation is complete"],
            "test_expectations": [],
            "required_capabilities": ["browser_automation"],
            "metadata": {},
        },
        context_bundle={},
        plan=None,
        enforce_tool_loop=True,
        repo_regression_benchmarks={},
        path_expansion_state={},
    )

    payload = json.loads(prompt)
    policy = payload["frontend_tool_dependency_policy"]
    frontend_plan_schema = payload["tool_request_contract"]["schemas"]["frontend_plan"]
    visual_analysis_schema = payload["tool_request_contract"]["schemas"]["visual_analysis"]
    browser_notes = payload["tool_request_contract"]["schemas"]["browser_automation"]["notes"]

    assert policy["frontend_plan_tool"] == "frontend_plan"
    assert policy["gui_browser_validation_tool"] == "browser_automation"
    assert policy["visual_analysis_tool"] == "visual_analysis"
    assert any("request frontend_plan before" in rule for rule in policy["rules"])
    assert frontend_plan_schema["required_arguments"]["plan_name"]
    assert "images" in frontend_plan_schema["optional_arguments"]
    assert "images" in visual_analysis_schema["required_arguments"]
    assert any("instead of inventing Playwright" in rule for rule in policy["rules"])
    assert any("request visual_analysis after browser_automation" in rule for rule in policy["rules"])
    assert any("request frontend_plan first and visual_analysis second" in rule for rule in policy["rules"])
    assert any("Use dependencies to report local_server" in rule for rule in policy["rules"])
    assert any("instead of creating ad hoc Playwright" in note for note in browser_notes)
    assert any("do not claim local server" in note for note in browser_notes)
    assert any("images are optional visual artifact references" in note for note in browser_notes)


def test_worker_prompt_preserves_source_read_file_traces_longer_than_generic_output():
    source = "\n".join(f"def generated_function_{index}(): return {index}" for index in range(180))

    prompt = build_worker_execution_prompt(
        task={
            "id": "task-1",
            "title": "Fix generated package",
            "goal": "Fix generated package.",
            "owned_paths": ["expense_splitter"],
            "acceptance_criteria": ["package specs pass"],
            "test_expectations": ["python -m pytest specs"],
            "metadata": {},
        },
        context_bundle={},
        plan=None,
        enforce_tool_loop=True,
        repo_regression_benchmarks={},
        path_expansion_state={},
        tool_traces=[
            ToolTrace(
                request_id="tool-1",
                tool_name="read_file",
                arguments={"path": "expense_splitter/__init__.py"},
                working_directory=".",
                status="succeeded",
                exit_code=0,
                summary="read expense_splitter/__init__.py",
                stdout=source,
                stderr="",
            )
        ],
        tool_round=2,
        max_tool_rounds=4,
    )

    trace = json.loads(prompt)["tool_loop"]["tool_traces"][0]
    assert trace["stdout"] == source
    assert "output_compacted" not in trace


def test_worker_prompt_compacted_test_traces_keep_exception_lines():
    long_stdout = "\n".join(
        [
            "============================= test session starts ==============================",
            "FAILED specs/spec_plugin_registry.py::test_cli_publish_resolve_and_export",
            *(f"line {index}: verbose pytest output" for index in range(300)),
            "E   AttributeError: 'PluginRegistry' object has no attribute '_record_audit'",
            "E   TypeError: PluginRegistry.enable() got an unexpected keyword argument 'actor'",
            "E   KeyError: 'dependencies_satisfied'",
            "E   SyntaxError: closing parenthesis does not match opening parenthesis",
            "E   Failed: DID NOT RAISE <class 'ValueError'>",
        ]
    )

    prompt = build_worker_execution_prompt(
        task={
            "id": "task-1",
            "title": "Build Plugin Registry Service",
            "goal": "Build local plugin registry service.",
            "owned_paths": ["plugin_registry"],
            "acceptance_criteria": ["specs pass"],
            "test_expectations": ["python -m pytest specs"],
            "metadata": {},
        },
        context_bundle={},
        plan=None,
        enforce_tool_loop=True,
        repo_regression_benchmarks={},
        path_expansion_state={},
        tool_traces=[
            ToolTrace(
                request_id="tool-1",
                tool_name="test_command",
                arguments={"command": ["python", "-m", "pytest", "specs"]},
                working_directory=".",
                status="failed",
                exit_code=1,
                summary="pytest failed",
                stdout=long_stdout,
                stderr="",
                error_class="command_failed",
            )
        ],
    )

    stdout = json.loads(prompt)["tool_loop"]["tool_traces"][0]["stdout"]
    assert "AttributeError" in stdout
    assert "unexpected keyword argument 'actor'" in stdout
    assert "KeyError" in stdout
    assert "SyntaxError" in stdout
    assert "DID NOT RAISE" in stdout


def test_worker_followup_prompt_uses_delta_payload():
    trace = ToolTrace(
        request_id="tool-1",
        tool_name="write_file",
        arguments={"path": "pkg/module.py", "content": "updated"},
        working_directory=".",
        status="succeeded",
        exit_code=0,
        summary="wrote pkg/module.py",
    )

    prompt = build_worker_execution_prompt(
        task={
            "id": "task-1",
            "title": "Fix balances",
            "goal": "Fix balances.",
            "owned_paths": ["pkg"],
            "acceptance_criteria": ["balances pass"],
            "test_expectations": ["python -m pytest specs"],
            "metadata": {},
        },
        context_bundle={"selected_paths": [{"path": f"pkg/{index}.py"} for index in range(50)]},
        plan={"summary": "full plan"},
        enforce_tool_loop=True,
        repo_regression_benchmarks={"coverage": {"command": "python -m pytest"}},
        path_expansion_state={"requests": []},
        tool_traces=[trace],
        tool_round=2,
        max_tool_rounds=3,
    )

    payload = json.loads(prompt)
    assert payload["prompt_mode"] == "tool_loop_followup_delta"
    assert "context_bundle" not in payload
    assert "repo_regression_benchmarks" not in payload
    assert "read that exact test file" in payload["instruction"]
    assert "Do not rerun the same failing validation" in payload["instruction"]
    assert payload["stable_context_refs"]["tool_request_contract"]
    assert "spec-visible APIs" in payload["stable_context_refs"]["public_spec_compatibility_contract"]
    assert payload["tool_loop"]["tool_traces"][0]["summary"] == "wrote pkg/module.py"


def test_worker_small_task_initial_prompt_uses_compact_context_and_inline_files():
    prompt = build_worker_execution_prompt(
        task={
            "id": "task-1",
            "title": "Fix discount bug",
            "goal": "Fix discount bug.",
            "owned_paths": ["invoice_math"],
            "acceptance_criteria": ["percent discounts work"],
            "test_expectations": ["python -m pytest specs"],
            "metadata": {"decomposition_source": "direct_small_task"},
        },
        context_bundle={
            "owned_paths": ["invoice_math"],
            "starting_points": {
                "primary_paths": [{"path": "invoice_math/discounts.py", "rank": 1, "reasons": ["verbose"]}],
                "primary_symbols": [{"path": "invoice_math/discounts.py", "qualified_name": "apply_discount", "reasons": ["verbose"]}],
            },
            "selected_paths": ["invoice_math/discounts.py"],
            "selected_symbols": [
                {
                    "path": "invoice_math/discounts.py",
                    "qualified_name": "apply_discount",
                    "signature": "def apply_discount(...)",
                    "reasons": ["verbose"],
                }
            ],
        },
        plan=None,
        enforce_tool_loop=True,
        repo_regression_benchmarks={},
        path_expansion_state={},
        tool_round=1,
        max_tool_rounds=3,
        small_task_mode=True,
        inline_file_context=[{"path": "invoice_math/discounts.py", "content": "def apply_discount(): pass\n"}],
    )

    payload = json.loads(prompt)
    assert payload["prompt_mode"] == "small_task_initial"
    assert payload["inline_file_context"][0]["content"] == "def apply_discount(): pass\n"
    assert payload["context_bundle"]["scope"] == "small_task_compact"
    assert payload["python_package_layout_contract"] == {
        "package_paths": ["invoice_math"],
        "rules": [
            "Put non-trivial domain logic in normal modules such as core.py.",
            "Put CLI entrypoint code for python -m PACKAGE in PACKAGE/__main__.py.",
            "Keep PACKAGE/__init__.py limited to public exports and lightweight metadata.",
        ],
    }
    public_contract = payload["public_spec_compatibility_contract"]
    assert "failing test traces" in public_contract["source"]
    assert any("CLI examples" in rule for rule in public_contract["rules"])
    assert any("missing method" in rule for rule in public_contract["rules"])
    assert any("read that exact test file" in rule for rule in public_contract["rules"])
    assert "reasons" not in payload["context_bundle"]["starting_points"]["primary_paths"][0]
    assert "repo_regression_benchmarks" not in payload
