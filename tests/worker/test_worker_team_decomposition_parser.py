import json

from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task, get_task
from asec.review.quality_benchmarks import regression_coverage_command_text
from asec.worker.team_decomposition_parser import PackageTaskView, parse_model_decomposition
from tests.worker.dispatcher_helpers import copy_worker_prompt, create_ready_dispatch_task


def test_team_decomposition_rejects_file_location_only_worker_tasks(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Assess backend maintainability",
        acceptance_criteria=["backend risks are understood"],
    )
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Locate backend files",
                        "goal": "Find the files and module paths involved in backend parsing.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["list exact file paths"],
                        "estimated_reads": 0,
                        "estimated_writes": 0,
                        "task_kind": "file_location",
                        "scope_kind": "file_location_only",
                    }
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert specs is None
    assert error is not None
    assert "file-location-only" in error
    assert "task intent metadata" in error


def test_team_decomposition_enforces_explicit_multi_worker_parent_contract(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Split Contract", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Library and CLI",
            goal=(
                "This task must be decomposed into ordered worker slices. "
                "First implement the library, then add the dependent CLI. "
                "Do not assign the whole task to one worker."
            ),
            owner_role="platform",
            owned_paths=["pkg/core.py", "pkg/__main__.py"],
            acceptance_criteria=["library and CLI work"],
            test_expectations=["pytest specs"],
        ),
    )
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Implement library",
                        "goal": "Implement the core library.",
                        "owned_paths": ["pkg/core.py"],
                        "acceptance_criteria": ["library and CLI work"],
                        "estimated_writes": 1,
                    }
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert specs is None
    assert error == "explicit parent multi-worker requirement needs at least two implementation slices"


def test_team_decomposition_allows_discovery_only_slice_for_analysis_parent(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Analysis Dispatch Project", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Run README/MVP Gap Audit",
            goal=(
                "Audit the current implementation as an analysis-only worker result. "
                "Do not modify repository files. Submit an analysis_report/no_change_decision."
            ),
            owner_role="platform",
            owned_paths=["."],
            acceptance_criteria=["analysis result references concrete files"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Audit current implementation",
                        "goal": "Read docs and code and submit an analysis report.",
                        "owned_paths": ["."],
                        "acceptance_criteria": ["report lists satisfied and missing requirements"],
                        "test_expectations": ["npm test"],
                        "task_kind": "audit",
                        "deliverable_types": ["analysis_report", "no_change_decision"],
                        "estimated_reads": 4,
                        "estimated_writes": 0,
                        "requires_code_change": False,
                        "requires_discovery": True,
                        "scope_kind": "analysis_slice",
                    }
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert error is None
    assert specs is not None
    assert specs[0].metadata["task_intent"]["audit_or_report"] is True
    assert specs[0].metadata["task_intent"]["requires_implementation"] is False


def test_team_decomposition_allows_dependent_read_only_validation_slice(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["extract parser wiring into a focused module"],
    )
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Extract parser wiring",
                        "goal": "Inspect the parser wiring, decide the extraction, and implement it or report a blocker.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["extract parser wiring into a focused module"],
                        "test_expectations": [regression_coverage_command_text()],
                        "estimated_reads": 4,
                        "estimated_writes": 1,
                    },
                    {
                        "title": "Run final specs validation",
                        "goal": "Validate the implementation against the parent acceptance criteria.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["full specs pass"],
                        "test_expectations": [regression_coverage_command_text()],
                        "dependencies": ["Extract parser wiring"],
                        "estimated_reads": 2,
                        "estimated_writes": 0,
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert error is None
    assert specs is not None
    assert [spec.title for spec in specs] == ["Extract parser wiring", "Run final specs validation"]


def test_team_decomposition_rejects_unowned_parent_acceptance(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["first behavior works", "second behavior works"],
    )
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "First behavior",
                        "goal": "Implement the first behavior.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["first behavior works"],
                        "parent_acceptance_owned": ["first behavior works"],
                        "focused_validation": ["focused first behavior evidence"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    }
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert specs is None
    assert error is not None
    assert "parent acceptance criteria are not owned" in error
    assert "second behavior works" in error


def test_team_decomposition_rejects_unknown_parent_acceptance_reference(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["known behavior works"],
    )
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Unknown behavior",
                        "goal": "Implement a mismatched behavior.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["unknown behavior works"],
                        "parent_acceptance_owned": ["unknown behavior works"],
                        "focused_validation": ["focused unknown behavior evidence"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    }
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert specs is None
    assert error is not None
    assert "references criteria outside parent acceptance" in error


def test_team_decomposition_accepts_parent_acceptance_owned_ids(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["first behavior works", "second behavior works"],
    )
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "First behavior",
                        "goal": "Implement the first behavior.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["first behavior works"],
                        "parent_acceptance_owned_ids": ["AC1"],
                        "focused_validation": ["focused first behavior evidence"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    },
                    {
                        "title": "Second behavior",
                        "goal": "Implement the second behavior.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["second behavior works"],
                        "parent_acceptance_owned_ids": ["AC2"],
                        "focused_validation": ["focused second behavior evidence"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert error is None
    assert specs is not None
    first_contract = specs[0].metadata["validation_contract"]
    assert first_contract["parent_acceptance_owned"] == ["first behavior works"]
    assert first_contract["parent_acceptance_owned_ids"] == ["AC1"]
    assert first_contract["parent_acceptance_id_map"]["second behavior works"] == "AC2"


def test_team_decomposition_rejects_unknown_dependency(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["first behavior works", "second behavior works"],
    )
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "First behavior",
                        "goal": "Implement the first behavior.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["first behavior works"],
                        "parent_acceptance_owned": ["first behavior works"],
                        "focused_validation": ["focused first behavior evidence"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    },
                    {
                        "title": "Second behavior",
                        "goal": "Implement the second behavior.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["second behavior works"],
                        "parent_acceptance_owned": ["second behavior works"],
                        "focused_validation": ["focused second behavior evidence"],
                        "dependencies": ["Missing foundation"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert specs is None
    assert error is not None
    assert "depends on unknown internal task" in error
    assert "Missing foundation" in error


def test_team_decomposition_rejects_cyclic_dependency_graph(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["first behavior works", "second behavior works"],
    )
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "First behavior",
                        "goal": "Implement the first behavior.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["first behavior works"],
                        "parent_acceptance_owned": ["first behavior works"],
                        "focused_validation": ["focused first behavior evidence"],
                        "dependencies": ["Second behavior"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    },
                    {
                        "title": "Second behavior",
                        "goal": "Implement the second behavior.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["second behavior works"],
                        "parent_acceptance_owned": ["second behavior works"],
                        "focused_validation": ["focused second behavior evidence"],
                        "dependencies": ["First behavior"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert specs is None
    assert error is not None
    assert "dependency graph contains a cycle" in error
    assert "First behavior" in error
    assert "Second behavior" in error


def test_team_decomposition_rejects_duplicate_dependency_titles(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["first behavior works", "second behavior works"],
    )
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Shared slice",
                        "goal": "Implement the first behavior.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["first behavior works"],
                        "parent_acceptance_owned": ["first behavior works"],
                        "focused_validation": ["focused first behavior evidence"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    },
                    {
                        "title": "Shared slice",
                        "goal": "Implement the second behavior.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["second behavior works"],
                        "parent_acceptance_owned": ["second behavior works"],
                        "focused_validation": ["focused second behavior evidence"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert specs is None
    assert error is not None
    assert "titles must be unique" in error
    assert "Shared slice" in error


def test_team_decomposition_normalizes_parent_acceptance_aliases_for_package_slices(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Build billing platform",
        acceptance_criteria=[
            "all JSON input entities are validated with clear errors",
            "state persists deterministically as JSON",
        ],
    )
    task = get_task(conn, task_id)
    package = {
        "title": "Domain foundation",
        "goal": "Implement validation and state.",
        "team_lead_role": "team_lead",
        "owned_paths": ["pkg"],
        "acceptance_criteria": [
            "All JSON entities are validated, including referential integrity, with clear errors.",
            "State persists deterministically as JSON.",
        ],
        "test_expectations": ["pytest tests/domain"],
        "metadata": {
            "parent_acceptance_id_map": {
                "all JSON input entities are validated with clear errors": "AC1",
                "state persists deterministically as JSON": "AC9",
            },
            "parent_acceptance_owned": [
                "all JSON input entities are validated with clear errors",
                "state persists deterministically as JSON",
            ],
        },
    }

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Validate inputs",
                        "goal": "Implement input validation.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["validation is clear"],
                        "parent_acceptance_owned": ["AC1"],
                        "focused_validation": ["focused validation tests"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    },
                    {
                        "title": "Persist state",
                        "goal": "Implement deterministic state.",
                        "owned_paths": ["pkg"],
                        "acceptance_criteria": ["state is deterministic"],
                        "parent_acceptance_owned": ["state persists deterministically as json"],
                        "focused_validation": ["focused state tests"],
                        "estimated_reads": 2,
                        "estimated_writes": 1,
                    },
                ]
            }
        ),
        parent_task=PackageTaskView(task, package),
        max_internal_tasks=4,
    )

    assert error is None
    assert specs is not None
    assert specs[0].metadata["validation_contract"]["parent_acceptance_owned"] == [
        "all JSON input entities are validated with clear errors"
    ]
    assert specs[1].metadata["validation_contract"]["parent_acceptance_owned"] == [
        "state persists deterministically as JSON"
    ]
    assert specs[1].metadata["validation_contract"]["parent_acceptance_owned_ids"] == ["AC9"]


def test_team_decomposition_repairs_dangling_empty_json_property(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Refactor package",
        acceptance_criteria=["first behavior works"],
    )
    task = get_task(conn, task_id)
    content = (
        '{"internal_tasks":[{"title":"First behavior","goal":"Implement first behavior.",'
        '"owned_paths":["pkg"],"acceptance_criteria":["first behavior works"],'
        '"parent_acceptance_owned":["AC1"],"focused_validation":["focused first behavior evidence"],'
        '"estimated_reads":2,"estimated_writes":1,""}]}'
    )

    specs, error = parse_model_decomposition(content, parent_task=task, max_internal_tasks=4)

    assert error is None
    assert specs is not None
    assert specs[0].metadata["validation_contract"]["parent_acceptance_owned"] == ["first behavior works"]


def test_team_decomposition_reports_requires_further_parent_split(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Build broad feature")
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "status": "requires_further_parent_split",
                "reason": "the requested feature spans too many independent surfaces",
            }
        ),
        parent_task=task,
        max_internal_tasks=2,
    )

    assert specs is None
    assert error == "requires_further_parent_split: the requested feature spans too many independent surfaces"


def test_team_decomposition_moves_regression_specs_after_implementation(conn, config):
    copy_worker_prompt(config)
    (config.root / "invoice_math").mkdir(parents=True, exist_ok=True)
    (config.root / "specs").mkdir(parents=True, exist_ok=True)
    project = conn.execute("SELECT id FROM projects LIMIT 1").fetchone()
    project_id = (
        project["id"]
        if project is not None
        else create_project(conn, config, ProjectCreate("Dispatch Project", "Desc", str(config.root)))
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Fix invoice discount bug",
            goal="Fix invoice discount behavior.",
            owner_role="platform",
            owned_paths=["invoice_math", "specs"],
            acceptance_criteria=["percentage discounts use percent-of-subtotal math"],
        ),
    )
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    conn.commit()
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Add Discount Regression Specs",
                        "goal": "Add or update focused pytest coverage for invoice discount behavior.",
                        "owned_paths": ["specs"],
                        "acceptance_criteria": ["percentage discount tests assert percent-of-subtotal math"],
                        "parent_acceptance_owned": ["percentage discounts use percent-of-subtotal math"],
                        "test_expectations": ["python -m pytest specs"],
                        "estimated_reads": 4,
                        "estimated_writes": 1,
                        "split_reason": "This slice is limited to regression coverage.",
                    },
                    {
                        "title": "Fix Discount Calculation",
                        "goal": "Update the invoice math implementation so percentage discounts subtract subtotal multiplied by percentage.",
                        "owned_paths": ["invoice_math"],
                        "acceptance_criteria": ["percentage discounts use percent-of-subtotal math"],
                        "parent_acceptance_owned": ["percentage discounts use percent-of-subtotal math"],
                        "test_expectations": ["python -m pytest specs"],
                        "dependencies": ["Add Discount Regression Specs"],
                        "estimated_reads": 5,
                        "estimated_writes": 2,
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert error is None
    assert specs is not None
    assert [spec.title for spec in specs] == ["Fix Discount Calculation", "Add Discount Regression Specs"]
    assert specs[1].dependencies == ["Fix Discount Calculation"]
    assert specs[1].metadata["order_normalized"] is True


def test_team_decomposition_does_not_invent_foundational_dependencies(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "todo_app",
        "Upgrade Todo CLI",
        acceptance_criteria=["due dates and priorities are supported"],
    )
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", (json.dumps(["python -m pytest specs"]), task_id))
    conn.commit()
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Add CLI Inputs For Due Date And Priority",
                        "goal": "Update add command flags for due and priority metadata.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["CLI accepts metadata flags"],
                        "parent_acceptance_owned": ["due dates and priorities are supported"],
                        "test_expectations": ["python -m pytest specs"],
                        "estimated_reads": 4,
                        "estimated_writes": 2,
                    },
                    {
                        "title": "Display And Sort Open Tasks",
                        "goal": "Render due dates and priority while sorting open tasks.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["list output is sorted"],
                        "parent_acceptance_owned": ["due dates and priorities are supported"],
                        "test_expectations": ["python -m pytest specs"],
                        "estimated_reads": 4,
                        "estimated_writes": 2,
                    },
                    {
                        "title": "Extend Task Model And Storage Compatibility",
                        "goal": "Extend the task model and JSON storage schema for due dates and priorities.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["task metadata is persisted"],
                        "parent_acceptance_owned": ["due dates and priorities are supported"],
                        "test_expectations": ["python -m pytest specs"],
                        "estimated_reads": 4,
                        "estimated_writes": 2,
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=5,
    )

    assert error is None
    assert specs is not None
    assert [spec.title for spec in specs] == [
        "Add CLI Inputs For Due Date And Priority",
        "Display And Sort Open Tasks",
        "Extend Task Model And Storage Compatibility",
        "Run Parent Acceptance Validation",
    ]
    assert specs[0].dependencies == []
    assert specs[1].dependencies == []
    assert specs[2].dependencies == []
    assert [spec.metadata["validation_scope"] for spec in specs] == [
        "deferred_parent",
        "deferred_parent",
        "deferred_parent",
        "parent",
    ]
    assert specs[3].title == "Run Parent Acceptance Validation"
    assert specs[3].dependencies == [
        "Add CLI Inputs For Due Date And Priority",
        "Display And Sort Open Tasks",
        "Extend Task Model And Storage Compatibility",
    ]


def test_team_decomposition_reserves_parent_validation_when_model_fills_task_cap(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "todo_app",
        "Upgrade Todo CLI",
        acceptance_criteria=["metadata works", "filters work"],
    )
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", (json.dumps(["python -m pytest specs"]), task_id))
    conn.commit()
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": f"Implementation Slice {index}",
                        "goal": "Implement part of the requested behavior.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["part works"],
                        "parent_acceptance_owned": ["metadata works" if index % 2 else "filters work"],
                        "test_expectations": ["python -m pytest specs"],
                        "estimated_reads": 3,
                        "estimated_writes": 2,
                    }
                    for index in range(1, 5)
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=4,
    )

    assert error is None
    assert specs is not None
    assert len(specs) == 4
    assert [spec.title for spec in specs] == [
        "Implementation Slice 1",
        "Implementation Slice 2",
        "Implementation Slice 3",
        "Implementation Slice 4",
    ]
    assert all(spec.metadata["validation_scope"] == "deferred_parent" for spec in specs)
    assert all(spec.metadata["parent_validation_needed"] is True for spec in specs)
    assert specs[-1].metadata["parent_validation_dependencies"] == [
        "Implementation Slice 1",
        "Implementation Slice 2",
        "Implementation Slice 3",
        "Implementation Slice 4",
    ]


def test_team_decomposition_stamps_model_authored_parent_validation_scope(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "todo_app", "Upgrade Todo CLI")
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", (json.dumps(["python -m pytest specs"]), task_id))
    conn.commit()
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Implement Todo Upgrade",
                        "goal": "Implement todo app changes.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["behavior works"],
                        "parent_acceptance_owned": ["todo_app is updated"],
                        "test_expectations": ["python -m pytest specs"],
                        "estimated_reads": 4,
                        "estimated_writes": 2,
                    },
                    {
                        "title": "Validate Todo CLI Upgrade",
                        "goal": "Run the parent task acceptance validation.",
                        "owned_paths": ["todo_app"],
                        "acceptance_criteria": ["parent tests pass"],
                        "test_expectations": ["python -m pytest specs"],
                        "dependencies": ["Implement Todo Upgrade"],
                        "estimated_reads": 2,
                        "estimated_writes": 0,
                        "task_kind": "validation",
                    },
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=5,
    )

    assert error is None
    assert specs is not None
    assert specs[1].metadata["validation_scope"] == "parent"


def test_team_decomposition_drops_forbidden_inline_eval_test_expectations(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "expense_splitter",
        "Create expense splitter",
        acceptance_criteria=["package imports"],
    )
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", (json.dumps(["python -m pytest specs"]), task_id))
    conn.commit()
    task = get_task(conn, task_id)

    specs, error = parse_model_decomposition(
        json.dumps(
            {
                "internal_tasks": [
                    {
                        "title": "Create Library API Foundation",
                        "goal": "Create the package foundation and public imports.",
                        "owned_paths": ["expense_splitter"],
                        "acceptance_criteria": ["package imports"],
                        "test_expectations": [
                            'python -c "import expense_splitter"',
                            "python - <<'PY'\nimport expense_splitter\nprint(expense_splitter.__all__)\nPY",
                        ],
                        "estimated_reads": 2,
                        "estimated_writes": 2,
                    }
                ]
            }
        ),
        parent_task=task,
        max_internal_tasks=5,
    )

    assert error is None
    assert specs is not None
    assert specs[0].test_expectations == []
