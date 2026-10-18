import asyncio
import json
import subprocess
from pathlib import Path

from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import ProjectCreate, TaskCreate
from asec.control.projects import create_project
from asec.control.states import transition_task
from asec.control.tasks import create_task
from asec.worker.worker_execution import execute_worker_task_async
from tests.worker.test_worker_execution import (
    AsyncEditingClient,
    EditingClient,
    ToolRequestClient,
    _copy_worker_prompt,
    execute_worker_task,
)


def test_execute_worker_task_uses_project_repo_path_for_supervised_tools(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)
    content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'external'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["external repo module is updated"],
                "notes": "Requested supervised write in target repo.",
            },
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_applicable",
                "failures": [],
                "acceptance_criteria_coverage": ["external repo module is updated"],
                "notes": "Done.",
            },
        }
    )

    result = execute_worker_task(conn, config, task_id=task_id, client=ToolRequestClient(content, final_content))

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []
    assert (repo / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'external'\n"
    assert not (config.root / "pkg" / "module.py").exists()


def test_execute_worker_task_sets_model_working_directory_to_project_repo_path(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)
    client = ToolRequestClient(
        json.dumps(
            {
                "tool_execution_requests": [],
                "worker_result": {
                    "tests_run": [],
                    "test_status": "not_applicable",
                    "failures": [],
                    "acceptance_criteria_coverage": ["external repo module inspected"],
                    "notes": "No changes needed.",
                },
            }
        )
    )

    execute_worker_task(conn, config, task_id=task_id, client=client)

    assert client.requests[0].working_directory == str(repo.resolve())


def test_execute_worker_task_detects_direct_edits_in_project_repo_path(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(repo, {"pkg/module.py": "def run():\n    return 'direct'\n"}),
    )

    assert result.changed_files == []
    assert result.failures == [
        "worker modified workspace directly instead of using supervised tool requests: pkg/module.py",
    ]
    assert (repo / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'direct'\n"


def test_execute_worker_task_blocks_project_root_edits_during_isolated_tool_loop(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _init_git_repo(repo)
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)

    result = execute_worker_task(
        conn,
        config,
        task_id=task_id,
        client=EditingClient(repo, {"pkg/module.py": "def run():\n    return 'wrong-root'\n"}),
        isolate_worktree=True,
    )

    assert result.changed_files == []
    assert result.failures == [
        "worker modified project root outside isolated worktree: pkg/module.py",
    ]


def test_execute_worker_task_async_blocks_project_root_edits_during_isolated_tool_loop(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _init_git_repo(repo)
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)

    result = asyncio.run(
        execute_worker_task_async(
            conn,
            config,
            task_id=task_id,
            client=AsyncEditingClient(repo, {"pkg/module.py": "def run():\n    return 'wrong-root'\n"}),
            isolate_worktree=True,
        )
    )

    assert result.changed_files == []
    assert result.failures == [
        "worker modified project root outside isolated worktree: pkg/module.py",
    ]


def test_execute_worker_task_prompt_marks_external_repo_coverage_unavailable(conn, config):
    _copy_worker_prompt(config)
    target_repo = config.root / "target_repo"
    (target_repo / "pkg").mkdir(parents=True)
    (target_repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("External Worker Project", "Desc", str(target_repo)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update external module",
            goal="Change external module behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["external module is updated"],
            test_expectations=["python -m pytest pkg"],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "blocked",
                "failures": [],
                "acceptance_criteria_coverage": [],
                "notes": "stop",
            },
        }
    )
    client = ToolRequestClient(content)

    execute_worker_task(conn, config, task_id=task_id, client=client)

    prompt = json.loads(client.requests[0].prompt)
    coverage = prompt["repo_regression_benchmarks"]["coverage"]
    assert coverage["command"] == []
    assert coverage["status"] == "repo_specific_command_required"
    assert coverage["measured_package"] is None
    assert "implement" in prompt["repo_regression_benchmarks"]["code_change_policy"]
    assert "allowlist approval" in prompt["repo_regression_benchmarks"]["code_change_policy"]
    assert "implement a scoped verification or coverage command" in prompt["result_expectation"]
    assert "metadata-only validation under .asec" in prompt["result_expectation"]
    assert "do not request bespoke python -c, shell, or inline assertion scripts" in prompt["result_expectation"]
    assert "test_command_policy" in prompt
    assert "arbitrary shell execution" in prompt["test_command_policy"]["forbidden"]
    assert prompt["task"]["test_expectations"] == ["python -m pytest pkg"]


def test_execute_worker_task_with_worktree_isolation_fallback_updates_external_non_git_repo(conn, config, tmp_path):
    _copy_worker_prompt(config)
    repo = tmp_path / "external-repo"
    repo.mkdir()
    (repo / "pkg").mkdir()
    (repo / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    _, task_id, _ = _create_ready_external_repo_task(conn, config, repo)
    content = json.dumps(
        {
            "tool_execution_requests": [
                {
                    "tool_name": "write_file",
                    "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'external'\n"},
                    "working_directory": ".",
                }
            ],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_run",
                "failures": [],
                "acceptance_criteria_coverage": ["external repo module is updated"],
                "notes": "Requested supervised write in target repo.",
            },
        }
    )
    final_content = json.dumps(
        {
            "tool_execution_requests": [],
            "worker_result": {
                "tests_run": [],
                "test_status": "not_applicable",
                "failures": [],
                "acceptance_criteria_coverage": ["external repo module is updated"],
                "notes": "Done.",
            },
        }
    )
    client = ToolRequestClient(content, final_content)

    result = execute_worker_task(conn, config, task_id=task_id, client=client, isolate_worktree=True)

    assert result.changed_files == ["pkg/module.py"]
    assert result.failures == []
    assert client.requests[0].metadata["worktree_isolated"] == "False"
    assert (repo / "pkg" / "module.py").read_text(encoding="utf-8") == "def run():\n    return 'external'\n"


def _create_ready_external_repo_task(conn, config, repo: Path):
    project_id = create_project(conn, config, ProjectCreate("External Worker Project", "Desc", str(repo)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update external worker module",
            goal="Change external worker module behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["external repo module is updated"],
        ),
    )
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    context = assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    return project_id, task_id, context


def _init_git_repo(repo: Path) -> None:
    subprocess.run(["git", "-C", str(repo), "init"], check=True, capture_output=True, text=True)
    subprocess.run(["git", "-C", str(repo), "add", "."], check=True, capture_output=True, text=True)
    subprocess.run(
        [
            "git",
            "-C",
            str(repo),
            "-c",
            "user.email=asec-tests@example.com",
            "-c",
            "user.name=ASEC Tests",
            "commit",
            "-m",
            "initial",
        ],
        check=True,
        capture_output=True,
        text=True,
    )
