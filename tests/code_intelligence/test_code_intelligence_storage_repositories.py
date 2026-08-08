from asec.code_intelligence import add_code_mapping_rule, scan_codebase_map
from asec.code_intelligence.storage.repositories.code_intelligence import delete_code_file_summary
from asec.code_intelligence.storage.repositories.code_intelligence import get_codebase_map as get_codebase_map_row
from asec.code_intelligence.storage.repositories.code_intelligence import get_codebase_map_id_for_project, get_project_repo_path
from asec.code_intelligence.storage.repositories.code_intelligence import insert_code_dependency_edge, list_code_dependency_edges
from asec.code_intelligence.storage.repositories.code_intelligence import insert_code_file, list_code_files
from asec.code_intelligence.storage.repositories.code_intelligence import insert_code_symbol, insert_symbol_description, list_code_symbols
from asec.code_intelligence.storage.repositories.code_intelligence import list_code_file_embeddings, list_embeddable_code_files
from asec.code_intelligence.storage.repositories.code_intelligence import list_code_mapping_rules, list_symbol_descriptions_with_symbols
from asec.code_intelligence.storage.repositories.code_intelligence import replace_code_file_summary
from asec.code_intelligence.storage.repositories.code_intelligence import update_code_file_scan_status
from asec.code_intelligence.storage.repositories.code_intelligence import update_codebase_map_scan_result
from asec.code_intelligence.storage.repositories.code_intelligence import update_task_context_bundle
from asec.control.projects import create_project
from asec.control.storage.repositories.tasks import get_task
from asec.control.tasks import create_task
from asec.control.models import ProjectCreate, TaskCreate
from asec.monitoring.artifacts import now


def test_code_intelligence_repository_updates_task_context_bundle(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Code Intel Repo", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], ["works"]),
    )

    update_task_context_bundle(conn, task_id=task_id, context_bundle_id="bundle-1", updated_at=now())

    assert get_project_repo_path(conn, project_id)["repo_path"] == str(config.root)
    assert get_task(conn, task_id)["context_bundle_id"] == "bundle-1"


def test_code_intelligence_repository_reads_map_and_files(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Code Map Repo", "Desc", str(config.root)))
    map_id = get_codebase_map_id_for_project(conn, project_id)["id"]

    update_codebase_map_scan_result(
        conn,
        codebase_map_id=map_id,
        status="ready",
        languages_json='["python"]',
        source_roots_json='["asec"]',
        test_roots_json='["tests"]',
        ignored_paths_json="[]",
        generated_paths_json="[]",
        unsupported_paths_json="[]",
        last_scan_at=now(),
        updated_at=now(),
    )
    insert_code_file(
        conn,
        code_file_id="file-1",
        codebase_map_id=map_id,
        path="asec/module.py",
        language="python",
        adapter="python_ast",
        content_hash="hash",
        is_supported=True,
        is_test=False,
        is_generated=False,
        scan_status="ready",
        last_scanned_at=now(),
        created_at=now(),
        updated_at=now(),
    )

    assert get_codebase_map_row(conn, map_id)["status"] == "ready"
    assert list_code_files(conn, codebase_map_id=map_id)[0]["path"] == "asec/module.py"


def test_code_intelligence_repository_inserts_symbols_and_descriptions(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Code Symbols Repo", "Desc", str(config.root)))
    map_id = get_codebase_map_id_for_project(conn, project_id)["id"]
    timestamp = now()
    insert_code_file(
        conn,
        code_file_id="file-symbols",
        codebase_map_id=map_id,
        path="asec/module.py",
        language="python",
        adapter="python_ast",
        content_hash="hash",
        is_supported=True,
        is_test=False,
        is_generated=False,
        scan_status="ready",
        last_scanned_at=timestamp,
        created_at=timestamp,
        updated_at=timestamp,
    )
    insert_code_symbol(
        conn,
        symbol_id="symbol-build",
        code_file_id="file-symbols",
        path="asec/module.py",
        language="python",
        symbol_type="function",
        name="build",
        qualified_name="build",
        signature="def build()",
        parent_symbol_id=None,
        line_start=1,
        line_end=2,
        visibility="public",
        created_at=timestamp,
    )
    insert_symbol_description(
        conn,
        description_id="description-build",
        code_symbol_id="symbol-build",
        source_hash="hash",
        description="Builds context.",
        source_type="docstring",
        source_quality="authoritative",
        metadata_json="{}",
        generated_at=timestamp,
    )

    assert list_code_symbols(conn, codebase_map_id=map_id)[0]["qualified_name"] == "build"
    descriptions = list_symbol_descriptions_with_symbols(conn, codebase_map_id=map_id)
    assert descriptions[0]["description"] == "Builds context."


def test_code_intelligence_repository_inserts_dependency_edges(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Code Edges Repo", "Desc", str(config.root)))
    map_id = get_codebase_map_id_for_project(conn, project_id)["id"]

    insert_code_dependency_edge(
        conn,
        edge_id="edge-1",
        codebase_map_id=map_id,
        source_path="asec/module.py",
        target="asec.other",
        target_path="asec/other.py",
        dependency_type="import",
        is_resolved=True,
        language="python",
        created_at=now(),
    )

    edges = list_code_dependency_edges(conn, codebase_map_id=map_id)
    assert edges[0]["target"] == "asec.other"
    assert edges[0]["target_path"] == "asec/other.py"
    assert edges[0]["is_resolved"] == 1


def test_code_intelligence_repository_reads_mapping_rules_and_symbol_descriptions(conn, config):
    (config.root / "module.py").write_text(
        'def build():\n    """Build context."""\n    return None\n',
        encoding="utf-8",
    )
    project_id = create_project(conn, config, ProjectCreate("Code Map Details", "Desc", str(config.root)))
    map_id = get_codebase_map_id_for_project(conn, project_id)["id"]

    scan_codebase_map(conn, config, map_id)
    rule_id = add_code_mapping_rule(
        conn,
        config,
        codebase_map_id=map_id,
        rule_type="source_root",
        path_pattern=".",
    )

    assert list_code_mapping_rules(conn, codebase_map_id=map_id)[0]["id"] == rule_id
    descriptions = list_symbol_descriptions_with_symbols(conn, codebase_map_id=map_id)
    assert descriptions[0]["qualified_name"] == "build"
    assert descriptions[0]["description"] == "Build context."


def test_code_intelligence_repository_replaces_code_file_embedding_summary(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Code Embeddings Repo", "Desc", str(config.root)))
    map_id = get_codebase_map_id_for_project(conn, project_id)["id"]
    timestamp = now()
    insert_code_file(
        conn,
        code_file_id="file-embeddable",
        codebase_map_id=map_id,
        path="asec/module.py",
        language="python",
        adapter="python_ast",
        content_hash="hash-1",
        is_supported=True,
        is_test=False,
        is_generated=False,
        scan_status="ready",
        last_scanned_at=timestamp,
        created_at=timestamp,
        updated_at=timestamp,
    )

    assert list_embeddable_code_files(conn, codebase_map_id=map_id)[0]["path"] == "asec/module.py"

    replace_code_file_summary(
        conn,
        summary_id="summary-old",
        project_id=project_id,
        scope_path="asec/module.py",
        source_hash="hash-1",
        summary="old",
        embedding_ref="artifact-old",
        generated_at=timestamp,
    )
    replace_code_file_summary(
        conn,
        summary_id="summary-new",
        project_id=project_id,
        scope_path="asec/module.py",
        source_hash="hash-2",
        summary="new",
        embedding_ref="artifact-new",
        generated_at=timestamp,
    )

    embeddings = list_code_file_embeddings(conn, project_id=project_id)
    assert [row["id"] for row in embeddings] == ["summary-new"]
    assert embeddings[0]["embedding_ref"] == "artifact-new"

    updated = update_code_file_scan_status(
        conn,
        codebase_map_id=map_id,
        path="asec/module.py",
        scan_status="stale",
        updated_at=timestamp,
    )
    deleted = delete_code_file_summary(conn, project_id=project_id, scope_path="asec/module.py")

    assert updated == 1
    assert list_code_files(conn, codebase_map_id=map_id)[0]["scan_status"] == "stale"
    assert deleted == 1
    assert list_code_file_embeddings(conn, project_id=project_id) == []
