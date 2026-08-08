import json

from asec.planning.architecture import approve_architecture_package, create_architecture_decision, create_architecture_package
from asec.planning.architecture_reviews import create_architecture_review
from asec.monitoring.artifacts import read_artifact
from asec.monitoring.audit import list_events
from asec.code_intelligence import (
    assemble_task_context,
    get_codebase_map,
    list_code_files,
    list_code_symbols,
    list_codebase_maps,
    list_symbol_descriptions,
    scan_codebase_map,
)
from asec.control.models import ProjectCreate, TaskCreate
from asec.planning.models import ArchitectureDecisionCreate, ArchitecturePackageCreate, ArchitectureReviewCreate, RequirementsUpdate, TeamBoundaryCreate
from asec.control.projects import create_project
from asec.planning.requirements import approve_requirements, update_requirements
from asec.control.tasks import create_task, get_task
from asec.planning.team_boundaries import create_team_boundary


def test_phase5_project_onboarding_scan_and_context_bundle_flow(conn, config):
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "__init__.py").write_text("", encoding="utf-8")
    (config.root / "pkg" / "worker.py").write_text(
        "\n".join(
            [
                "import json",
                "",
                "class Worker:",
                "    \"\"\"Coordinates worker execution.\"\"\"",
                "",
                "    def run(self, payload: dict[str, str]) -> str:",
                "        return json.dumps(payload)",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    (config.root / "README.md").write_text("# Project\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Phase 5", "Code intelligence", str(config.root)))
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]

    empty_map = get_codebase_map(conn, map_id)
    assert empty_map["status"] == "empty"
    assert empty_map["languages"] == []

    _approve_architecture_with_team_boundary(conn, config, project_id, owned_paths=["pkg"])
    scan_result = scan_codebase_map(conn, config, map_id, actor="scanner")
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update worker",
            goal="Change Worker behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["worker behavior is updated"],
        ),
    )

    context = assemble_task_context(conn, config, task_id, actor="planner")

    ready_map = get_codebase_map(conn, map_id)
    assert scan_result["codebase_map_id"] == map_id
    assert ready_map["status"] == "ready"
    assert ready_map["languages"] == ["python"]
    assert "README.md" in ready_map["unsupported_paths"]
    files = list_code_files(conn, codebase_map_id=map_id)
    assert [file["path"] for file in files] == ["README.md", "pkg/__init__.py", "pkg/worker.py"]
    assert context["code_intelligence"]["enforced"] is True
    assert context["code_intelligence"]["map_id"] == map_id
    assert context["code_intelligence"]["map_status"] == "ready"
    assert context["selected_paths"] == ["pkg/__init__.py", "pkg/worker.py"]
    assert [symbol["qualified_name"] for symbol in context["selected_symbols"]] == ["Worker", "Worker.run"]
    assert context["dependency_edges"] == [
        {
            "source_path": "pkg/worker.py",
            "target": "json",
            "target_path": None,
            "dependency_type": "import",
            "is_resolved": False,
            "language": "python",
        }
    ]
    assert context["ownership_hints"][0]["source"] == "approved_team_boundary"
    assert context["ownership_hints"][0]["matched_paths"] == ["pkg/__init__.py", "pkg/worker.py"]
    descriptions = list_symbol_descriptions(conn, codebase_map_id=map_id)
    assert any(
        description["qualified_name"] == "Worker"
        and description["source_type"] == "docstring"
        and description["description"] == "Coordinates worker execution."
        for description in descriptions
    )
    assert any(
        description["qualified_name"] == "Worker.run"
        and description["source_type"] == "metadata"
        and description["metadata"] == {
            "parameters": "payload: dict[str, str]",
            "return_annotation": "str",
        }
        for description in descriptions
    )
    task = get_task(conn, task_id)
    assert task["context_bundle_id"] == context["context_bundle_id"]
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (context["context_bundle_id"],)).fetchone()
    payload = json.loads(read_artifact(config, artifact["content_ref"]))
    assert artifact["artifact_type"] == "context_bundle"
    assert payload["selected_paths"] == context["selected_paths"]
    event_types = [event["event_type"] for event in list_events(conn, limit=50)]
    assert "codebase_map.created" in event_types
    assert "codebase_map.scanned" in event_types
    assert "task_context.assembled" in event_types


def _approve_architecture_with_team_boundary(conn, config, project_id: str, *, owned_paths: list[str]) -> str:
    update_requirements(
        conn,
        config,
        RequirementsUpdate(
            project_id=project_id,
            target_users=["operator"],
            core_workflows=["code intelligence context assembly"],
            data_model_expectations=["codebase maps", "team boundaries"],
            integrations=["none"],
            assumptions=["local repository"],
            acceptance_criteria=["context bundle is assembled"],
            non_functional_requirements=["auditable"],
        ),
    )
    approve_requirements(conn, config, project_id)
    package_id = create_architecture_package(
        conn,
        config,
        ArchitecturePackageCreate(
            project_id=project_id,
            summary="Phase 5 code intelligence architecture",
            stack_direction="Python CLI",
            data_model_direction="SQLite plus artifacts",
            api_boundaries=["context assembly consumes codebase maps"],
            testing_strategy="pytest integration coverage",
            security_assumptions=["local supervised execution"],
        ),
    )
    create_architecture_decision(
        conn,
        config,
        ArchitectureDecisionCreate(
            project_id=project_id,
            title="Use codebase maps for context",
            context="Workers need scoped repository context",
            decision="Assemble context from ready codebase maps",
            consequences="Tasks use scanned symbols and dependencies",
            alternatives_considered=["raw search only"],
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
    approve_architecture_package(conn, config, package_id, actor="lead")
    return create_team_boundary(
        conn,
        config,
        TeamBoundaryCreate(
            architecture_package_id=package_id,
            name="Platform",
            responsibilities=["Own code intelligence context assembly"],
            owned_paths=owned_paths,
            interfaces=["context bundle"],
        ),
    )
