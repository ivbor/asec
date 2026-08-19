import json

import pytest

from asec.control.approvals import create_approval
from asec.planning.architecture import approve_architecture_package, create_architecture_decision, create_architecture_package
from asec.planning.architecture_reviews import create_architecture_review
from asec.monitoring.artifacts import read_artifact
from asec.code_intelligence import (
    add_code_mapping_rule,
    assemble_task_context,
    list_codebase_maps,
    scan_codebase_map,
)
from asec.control.models import ApprovalCreate, ProjectCreate, TaskCreate
from asec.planning.models import ArchitectureDecisionCreate, ArchitecturePackageCreate, ArchitectureReviewCreate, RequirementsUpdate, TeamBoundaryCreate
from asec.control.projects import create_project
from asec.planning.requirements import approve_requirements, update_requirements
from asec.control.tasks import create_task, get_task
from asec.planning.team_boundaries import create_team_boundary
from asec.tracing import list_trace_events


def test_assemble_task_context_uses_ready_codebase_map(conn, config):
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "module.py").write_text(
        "import json\n\nclass Worker:\n    def run(self):\n        return json.dumps({})\n",
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Context", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    scan_traces = list_trace_events(conn, project_id=project_id, event_type="code_intelligence.map.scanned")
    assert len(scan_traces) == 1
    assert scan_traces[0]["target_id"] == map_id
    assert scan_traces[0]["metadata"]["file_count"] == 1
    assert scan_traces[0]["metadata"]["languages"] == ["python"]
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update worker",
            goal="Change Worker behavior",
            owner_role="engineer",
            owned_paths=["pkg"],
            acceptance_criteria=["worker is updated"],
        ),
    )

    context = assemble_task_context(conn, config, task_id, actor="planner")

    assert context["code_intelligence"]["enforced"] is True
    assert context["code_intelligence"]["map_id"] == map_id
    assert context["code_intelligence"]["map_status"] == "ready"
    assert context["code_intelligence"]["waived"] is False
    assert context["selected_paths"] == ["pkg/module.py"]
    assert context["starting_points"]["primary_paths"] == context["ranked_paths"][:8]
    assert context["starting_points"]["primary_symbols"] == context["ranked_symbols"][:12]
    assert "should not spend a standalone task locating files" in context["starting_points"]["purpose"]
    assert [symbol["qualified_name"] for symbol in context["selected_symbols"]] == ["Worker", "Worker.run"]
    assert [edge["target"] for edge in context["dependency_edges"]] == ["json"]
    task = get_task(conn, task_id)
    assert task["context_bundle_id"] == context["context_bundle_id"]
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (context["context_bundle_id"],)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["selected_paths"] == ["pkg/module.py"]
    assert payload["starting_points"] == context["starting_points"]
    assert artifact["artifact_type"] == "context_bundle"
    context_traces = list_trace_events(conn, task_id=task_id, event_type="code_intelligence.context.assembled")
    assert len(context_traces) == 1
    assert context_traces[0]["target_id"] == task_id
    assert context_traces[0]["metadata"]["context_bundle_id"] == context["context_bundle_id"]
    assert context_traces[0]["metadata"]["selected_path_count"] == 1
    assert context_traces[0]["metadata"]["selected_symbol_count"] == 2


def test_assemble_task_context_derives_ownership_hints_from_approved_team_boundaries(conn, config):
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    (config.root / "docs").mkdir()
    (config.root / "docs" / "readme.md").write_text("# Docs\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Owned Context", "Desc", str(config.root)))
    update_requirements(
        conn,
        config,
        RequirementsUpdate(
            project_id=project_id,
            target_users=["operator"],
            core_workflows=["context assembly"],
            data_model_expectations=["team boundaries"],
            integrations=["none"],
            assumptions=["approved architecture owns routing"],
            acceptance_criteria=["ownership hints are derived"],
            non_functional_requirements=["auditable"],
        ),
    )
    approve_requirements(conn, config, project_id)
    package_id = create_architecture_package(
        conn,
        config,
        ArchitecturePackageCreate(
            project_id=project_id,
            summary="Context architecture",
            stack_direction="Python CLI",
            data_model_direction="SQLite",
            api_boundaries=["context assembly reads team boundaries"],
            testing_strategy="pytest",
            security_assumptions=["local"],
        ),
    )
    create_architecture_decision(
        conn,
        config,
        ArchitectureDecisionCreate(
            project_id=project_id,
            title="Use derived ownership",
            context="Code intelligence needs ownership signals",
            decision="Derive ownership from approved team boundaries",
            consequences="No duplicate editable ownership map",
            alternatives_considered=["manual code-map ownership rules"],
        ),
    )
    create_architecture_review(
        conn,
        config,
            ArchitectureReviewCreate(
                architecture_package_id=package_id,
                reviewer_role="engineering_lead",
                verdict="approve",
                findings=[],
                required_changes=[],
            ),
    )
    approve_architecture_package(conn, config, package_id)
    boundary_id = create_team_boundary(
        conn,
        config,
        TeamBoundaryCreate(
            architecture_package_id=package_id,
            name="Platform",
            responsibilities=["Own context assembly"],
            owned_paths=["pkg"],
            interfaces=["context bundle"],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update context",
            goal="Use ownership hints",
            owner_role="engineer",
            owned_paths=["pkg", "docs"],
            acceptance_criteria=["ownership hint is present"],
        ),
    )

    context = assemble_task_context(conn, config, task_id)

    assert context["selected_paths"] == ["docs/readme.md", "pkg/module.py"]
    assert context["ownership_hints"] == [
        {
            "source": "approved_team_boundary",
            "team_boundary_id": boundary_id,
            "architecture_package_id": package_id,
            "name": "Platform",
            "responsibilities": ["Own context assembly"],
            "owned_paths": ["pkg"],
            "matched_paths": ["pkg/module.py"],
        }
    ]
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (context["context_bundle_id"],)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert payload["ownership_hints"][0]["team_boundary_id"] == boundary_id


def test_assemble_task_context_ranks_paths_and_symbols_without_pruning(conn, config):
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "context_assembly.py").write_text(
        "\n".join(
            [
                "def assemble_task_context(task_id: str) -> dict[str, str]:",
                "    \"\"\"Assemble task context for workers.\"\"\"",
                "    return {'task_id': task_id}",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (config.root / "pkg" / "unrelated.py").write_text("def other():\n    return None\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Ranked Context", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update context assembly",
            goal="Change assemble task context behavior",
            owner_role="engineer",
            owned_paths=["pkg"],
            acceptance_criteria=["context is ranked"],
        ),
    )

    context = assemble_task_context(conn, config, task_id)

    assert context["selected_paths"] == ["pkg/context_assembly.py", "pkg/unrelated.py"]
    assert context["ranked_paths"][0]["path"] == "pkg/context_assembly.py"
    assert "task_term_in_path:context" in context["ranked_paths"][0]["reasons"]
    assert "symbol_match:assemble_task_context:task_term_in_symbol:assemble" in context["ranked_paths"][0]["reasons"]
    assert context["ranked_symbols"][0]["qualified_name"] == "assemble_task_context"
    assert "task_term_in_symbol:assemble" in context["ranked_symbols"][0]["reasons"]
    assert context["ranked_symbols"][0]["rank"] == 1


def test_assemble_task_context_blocks_stale_codebase_map_without_waiver(conn, config):
    (config.root / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Stale Context", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    add_code_mapping_rule(conn, config, codebase_map_id=map_id, rule_type="source_root", path_pattern=".")
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Task",
            goal="Do it",
            owner_role="engineer",
            owned_paths=["module.py"],
            acceptance_criteria=["works"],
        ),
    )

    with pytest.raises(ValueError, match="ready codebase map or explicit code intelligence waiver"):
        assemble_task_context(conn, config, task_id)


def test_assemble_task_context_records_waiver_fallback_for_stale_map(conn, config):
    (config.root / "module.py").write_text("VALUE = 1\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Waived Context", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    add_code_mapping_rule(conn, config, codebase_map_id=map_id, rule_type="source_root", path_pattern=".")
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Task",
            goal="Do it",
            owner_role="engineer",
            owned_paths=["module.py"],
            acceptance_criteria=["works"],
        ),
    )
    waiver_id = create_approval(
        conn,
        config,
        ApprovalCreate(
            target_type="code_intelligence_waiver",
            target_id=task_id,
            project_id=project_id,
            task_id=task_id,
            decision="approved",
            actor="lead",
            reason="map is stale because this task is about remapping roots",
            metadata={"fallback_reason": "operator approved raw search fallback"},
        ),
    )

    context = assemble_task_context(conn, config, task_id)

    assert context["code_intelligence"]["map_status"] == "stale"
    assert context["code_intelligence"]["waived"] is True
    assert context["code_intelligence"]["waiver_id"] == waiver_id
    assert context["code_intelligence"]["fallback"] == "raw_search"
    assert context["code_intelligence"]["fallback_reason"] == "operator approved raw search fallback"


def test_assemble_task_context_surfaces_unsupported_paths_in_scope(conn, config):
    (config.root / "README.md").write_text("# Project\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Unsupported Context", "Desc", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update docs",
            goal="Change docs",
            owner_role="writer",
            owned_paths=["README.md"],
            acceptance_criteria=["docs are updated"],
        ),
    )

    context = assemble_task_context(conn, config, task_id)

    assert context["selected_paths"] == ["README.md"]
    assert context["selected_symbols"] == []
    assert context["unsupported_paths"] == ["README.md"]
