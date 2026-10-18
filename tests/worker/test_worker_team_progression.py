import asyncio
import json
import random

from asec.monitoring.artifacts import write_artifact
from asec.control.tasks import get_task
from asec.storage.db import connect
from asec.worker.dispatch_team_selection import select_parallel_ready_team_tasks
from asec.worker.execution_results import WorkerExecutionResult
from asec.worker.subloop_results import WorkerSubloopAttemptExecutionResult, WorkerSubloopRunResult
from asec.worker.team_decomposition_parser import parse_model_decomposition
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_teams import (
    append_worker_team_tasks,
    complete_worker_team_task,
    create_worker_team,
    create_worker_team_tasks,
    list_ready_worker_team_tasks,
    list_worker_team_tasks,
    list_worker_teams,
    start_worker_team_task,
)
from asec.worker.dispatch_team_results import record_worker_team_slice_result as record_worker_team_slice_result_async
from tests.worker.dispatcher_helpers import create_ready_dispatch_task


def record_worker_team_slice_result(*args, **kwargs):
    return asyncio.run(record_worker_team_slice_result_async(*args, **kwargs))


def test_large_random_dependency_decomposition_repairs_blocked_prerequisites_with_fresh_db_reads(conn, config):
    rng = random.Random(20261013)
    task_count = 96
    acceptance = [f"slice {index:02d} behavior is implemented" for index in range(task_count)]
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Stress dependency decomposition",
        acceptance_criteria=acceptance,
    )
    parent_task = get_task(conn, task_id)
    titles = [f"Slice {index:02d}" for index in range(task_count)]
    items = []
    expected_dependencies: dict[str, list[str]] = {}
    for index, title in enumerate(titles):
        dependency_count = rng.randint(0, min(6, index))
        dependencies = sorted(rng.sample(titles[:index], dependency_count)) if dependency_count else []
        if index and index % 7 == 0 and titles[index - 1] not in dependencies:
            dependencies.append(titles[index - 1])
            dependencies = sorted(dependencies)
        expected_dependencies[title] = dependencies
        items.append(
            {
                "title": title,
                "goal": f"Implement deterministic slice {index:02d}.",
                "owned_paths": [f"pkg/slice_{index:02d}.py"],
                "acceptance_criteria": [acceptance[index]],
                "parent_acceptance_owned": [acceptance[index]],
                "focused_validation": [f"focused deterministic validation for {title}"],
                "test_expectations": [f"pytest -q specs/test_slice_{index:02d}.py"],
                "dependencies": dependencies,
                "estimated_reads": rng.randint(1, 4),
                "estimated_writes": 1,
                "split_reason": "Deterministic dependency stress slice.",
            }
        )
    shuffled_items = list(items)
    rng.shuffle(shuffled_items)

    specs, error = parse_model_decomposition(
        json.dumps({"internal_tasks": shuffled_items}),
        parent_task=parent_task,
        max_internal_tasks=task_count,
    )

    assert error is None
    assert specs is not None
    assert len(specs) == task_count
    positions = {spec.title: index for index, spec in enumerate(specs)}
    for spec in specs:
        assert spec.dependencies == expected_dependencies[spec.title]
        assert all(positions[dependency] < positions[spec.title] for dependency in spec.dependencies)
        assert spec.metadata["validation_contract"]["primary_validation"]

    team_id = create_worker_team(conn, config, task_id=task_id, max_internal_tasks=task_count)
    create_worker_team_tasks(conn, config, worker_team_id=team_id, specs=specs)
    conn.commit()

    dependents_by_title = {title: [] for title in titles}
    for title, dependencies in expected_dependencies.items():
        for dependency in dependencies:
            dependents_by_title[dependency].append(title)
    failure_titles = {
        title
        for title, dependents in sorted(
            dependents_by_title.items(),
            key=lambda item: (-len(item[1]), item[0]),
        )[:14]
        if dependents
    }
    repair_failure_titles = {
        title
        for title in sorted(failure_titles, key=lambda item: (-len(dependents_by_title[item]), item))[:6]
    }
    assert len(failure_titles) >= 10
    assert len(repair_failure_titles) >= 4

    completed_titles: set[str] = set()
    completed_ids: set[str] = set()
    blocked_titles: set[str] = set()
    blocked_repair_titles: set[str] = set()
    repair_titles: dict[str, str] = {}
    repair_origins: dict[str, str] = {}

    original_title_set = set(titles)
    while not original_title_set <= completed_titles:
        with connect(config) as fresh:
            ready = list_ready_worker_team_tasks(fresh, team_id, limit=task_count, config=config)
            parallel_ready = select_parallel_ready_team_tasks(fresh, team_id, limit=8, config=config)
        assert ready
        assert parallel_ready
        for task in ready:
            _assert_dependencies_satisfied_by_repairs(task, completed_titles, repair_titles)
        for task in parallel_ready:
            _assert_dependencies_satisfied_by_repairs(task, completed_titles, repair_titles)

        next_task = min(ready, key=lambda task: _stress_task_position(str(task["title"]), positions, repair_origins))
        assert next_task["id"] not in completed_ids
        start_worker_team_task(conn, config, worker_team_task_id=str(next_task["id"]))
        title = str(next_task["title"])
        if title in failure_titles and title not in blocked_titles:
            complete_worker_team_task(
                conn,
                config,
                worker_team_task_id=str(next_task["id"]),
                status="blocked",
                blocker=(
                    "result_contract_error: deterministic stress prerequisite over-claimed acceptance; "
                    "result_contract_error: deliverable claimed satisfied without recorded changed files"
                ),
            )
            blocked_titles.add(title)
            repair_title = f"{title} continuation"
            append_worker_team_tasks(
                conn,
                config,
                worker_team_id=team_id,
                specs=[
                    WorkerTeamTaskSpec(
                        title=repair_title,
                        goal=f"Repair blocked prerequisite {title} before dependent work continues.",
                        owned_paths=list(next_task["owned_paths"]),
                        acceptance_criteria=list(next_task["acceptance_criteria"]),
                        test_expectations=list(next_task["test_expectations"]),
                        dependencies=list(next_task["dependencies"]),
                        assigned_role=str(next_task["assigned_role"]),
                        metadata={
                            "continued_from_worker_team_task_id": str(next_task["id"]),
                            "retry_mode": "same_slice",
                            "estimated_writes": 0,
                            "max_read_file_requests": 20,
                        },
                    )
                ],
            )
            complete_worker_team_task(
                conn,
                config,
                worker_team_task_id=str(next_task["id"]),
                status="skipped",
                blocker="continued by same-slice worker-team parent review",
            )
            repair_titles[title] = repair_title
            repair_origins[repair_title] = title
            conn.commit()
            with connect(config) as fresh:
                ready_after_repair = list_ready_worker_team_tasks(fresh, team_id, limit=task_count, config=config)
            ready_titles = {str(task["title"]) for task in ready_after_repair}
            assert repair_title in ready_titles
            assert not set(dependents_by_title[title]).intersection(ready_titles)
            continue
        original_for_task = _original_title_for_completion(title, repair_origins)
        if (
            original_for_task in repair_failure_titles
            and title == repair_titles.get(original_for_task)
            and title not in blocked_repair_titles
        ):
            complete_worker_team_task(
                conn,
                config,
                worker_team_task_id=str(next_task["id"]),
                status="blocked",
                blocker=(
                    "result_contract_error: deterministic repair still lacks focused evidence; "
                    "result_contract_error: continuation claimed validation without tool evidence"
                ),
            )
            blocked_repair_titles.add(title)
            second_repair_title = f"{original_for_task} continuation 2"
            append_worker_team_tasks(
                conn,
                config,
                worker_team_id=team_id,
                specs=[
                    WorkerTeamTaskSpec(
                        title=second_repair_title,
                        goal=f"Repair failed continuation for prerequisite {original_for_task}.",
                        owned_paths=list(next_task["owned_paths"]),
                        acceptance_criteria=list(next_task["acceptance_criteria"]),
                        test_expectations=list(next_task["test_expectations"]),
                        dependencies=list(next_task["dependencies"]),
                        assigned_role=str(next_task["assigned_role"]),
                        metadata={
                            "continued_from_worker_team_task_id": str(next_task["id"]),
                            "retry_mode": "same_slice",
                            "estimated_writes": 0,
                            "max_read_file_requests": 30,
                        },
                    )
                ],
            )
            complete_worker_team_task(
                conn,
                config,
                worker_team_task_id=str(next_task["id"]),
                status="skipped",
                blocker="continued by same-slice worker-team parent review",
            )
            repair_titles[original_for_task] = second_repair_title
            repair_origins[second_repair_title] = original_for_task
            conn.commit()
            with connect(config) as fresh:
                ready_after_second_repair = list_ready_worker_team_tasks(fresh, team_id, limit=task_count, config=config)
            ready_titles = {str(task["title"]) for task in ready_after_second_repair}
            assert second_repair_title in ready_titles
            assert not set(dependents_by_title[original_for_task]).intersection(ready_titles)
            continue
        complete_worker_team_task(conn, config, worker_team_task_id=str(next_task["id"]), status="succeeded")
        conn.commit()
        original_title = _original_title_for_completion(title, repair_origins)
        completed_titles.add(original_title)
        completed_titles.add(title)
        completed_ids.add(str(next_task["id"]))

    with connect(config) as fresh:
        assert list_ready_worker_team_tasks(fresh, team_id, limit=task_count, config=config) == []
        persisted = list_worker_team_tasks(fresh, team_id)
    assert len(persisted) == task_count + len(blocked_titles) + len(blocked_repair_titles)
    assert {task["status"] for task in persisted} == {"skipped", "succeeded"}
    assert {task["title"] for task in persisted if task["status"] == "skipped"} == blocked_titles | blocked_repair_titles
    assert {task["title"] for task in persisted if task["title"] in repair_titles.values()} == set(repair_titles.values())


def _assert_dependencies_satisfied_by_repairs(
    task: dict[str, object],
    completed_titles: set[str],
    repair_titles: dict[str, str],
) -> None:
    for dependency in task["dependencies"]:
        assert dependency in completed_titles or repair_titles.get(str(dependency)) in completed_titles


def _original_title_for_completion(title: str, repair_origins: dict[str, str]) -> str:
    current = title
    seen: set[str] = set()
    while current in repair_origins and current not in seen:
        seen.add(current)
        current = repair_origins[current]
    return current


def _stress_task_position(title: str, positions: dict[str, int], repair_origins: dict[str, str]) -> int:
    return positions[_original_title_for_completion(title, repair_origins)]


def test_superseded_worker_dependency_is_ready_for_replacement(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Refactor package")
    team_id = create_worker_team(conn, config, task_id=task_id)
    task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Old slice",
                goal="Old slice was replaced.",
                owned_paths=["pkg"],
                acceptance_criteria=["old slice replaced"],
            ),
            WorkerTeamTaskSpec(
                title="Replacement slice",
                goal="Continue with the replacement.",
                owned_paths=["pkg"],
                acceptance_criteria=["replacement runs"],
                dependencies=["Old slice"],
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=task_ids[0],
        status="skipped",
        blocker="superseded by team-lead replan",
    )

    ready = list_ready_worker_team_tasks(conn, team_id)

    assert [task["title"] for task in ready] == ["Replacement slice"]


def test_replanned_repair_runs_before_downstream_superseded_dependency(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Refactor package")
    team_id = create_worker_team(conn, config, task_id=task_id)
    finished_id, superseded_id, downstream_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Finished slice",
                goal="Already completed.",
                owned_paths=["pkg"],
                acceptance_criteria=["finished"],
            ),
            WorkerTeamTaskSpec(
                title="Superseded slice",
                goal="Old work that needs repair.",
                owned_paths=["pkg"],
                acceptance_criteria=["old behavior works"],
                dependencies=["Finished slice"],
            ),
            WorkerTeamTaskSpec(
                title="Downstream slice",
                goal="Build on the repaired behavior.",
                owned_paths=["pkg"],
                acceptance_criteria=["downstream behavior works"],
                dependencies=["Superseded slice"],
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=finished_id, status="succeeded")
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=superseded_id,
        status="skipped",
        blocker="superseded by team-lead replan",
    )
    append_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Repair slice",
                goal="Repair the superseded work before downstream slices continue.",
                owned_paths=["pkg"],
                acceptance_criteria=["old behavior works"],
                dependencies=["Finished slice"],
                metadata={"replanned": True, "replan_retry_internal_task_ids": [superseded_id]},
            )
        ],
    )

    ready = list_ready_worker_team_tasks(conn, team_id, limit=2)

    assert [task["title"] for task in ready] == ["Repair slice"]
    assert downstream_id not in {task["id"] for task in ready}


def test_ready_worker_team_tasks_wait_for_pending_slices_before_parent_validation(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Build feature")
    team_id = create_worker_team(conn, config, task_id=task_id)
    implementation = WorkerTeamTaskSpec(
        title="Implementation slice",
        goal="Implement enough of the feature to satisfy parent specs.",
        owned_paths=["pkg"],
        acceptance_criteria=["parent behavior works"],
        test_expectations=["pytest specs"],
        metadata={"validation_scope": "deferred_parent"},
    )
    docs = WorkerTeamTaskSpec(
        title="Docs follow-up",
        goal="Document the completed behavior.",
        owned_paths=["README.md"],
        acceptance_criteria=["docs are updated"],
        metadata={"validation_scope": "deferred_parent"},
    )
    parent_validation = WorkerTeamTaskSpec(
        title="Run Parent Acceptance Validation",
        goal="Run the parent acceptance tests.",
        owned_paths=["pkg"],
        acceptance_criteria=["parent tests pass"],
        test_expectations=["pytest specs"],
        dependencies=["Docs follow-up"],
        metadata={"validation_scope": "parent", "verification_only": True},
    )
    first_id, docs_id, validation_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[implementation, docs, parent_validation],
    )
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        {
            "changed_files": ["pkg/module.py"],
            "test_status": "passed",
            "tests_run": ["pytest specs"],
            "acceptance_criteria_coverage": ["parent behavior works"],
        },
        created_by="test",
        project_id=get_task(conn, task_id)["project_id"],
        task_id=task_id,
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=first_id,
        status="succeeded",
        result_ref=result_ref,
    )

    ready = list_ready_worker_team_tasks(conn, team_id, config=config)

    assert [task["id"] for task in ready] == [docs_id]
    assert validation_id not in [task["id"] for task in ready]


def test_ready_worker_team_tasks_prioritize_parent_validation_after_all_slices_complete(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Build feature")
    team_id = create_worker_team(conn, config, task_id=task_id)
    implementation = WorkerTeamTaskSpec(
        title="Implementation slice",
        goal="Implement enough of the feature to satisfy parent specs.",
        owned_paths=["pkg"],
        acceptance_criteria=["parent behavior works"],
        test_expectations=["pytest specs"],
        metadata={"validation_scope": "deferred_parent"},
    )
    docs = WorkerTeamTaskSpec(
        title="Docs follow-up",
        goal="Document the completed behavior.",
        owned_paths=["README.md"],
        acceptance_criteria=["docs are updated"],
        metadata={"validation_scope": "deferred_parent"},
    )
    cleanup = WorkerTeamTaskSpec(
        title="Cleanup follow-up",
        goal="Perform terminal cleanup.",
        owned_paths=["pkg"],
        acceptance_criteria=["cleanup is done"],
    )
    parent_validation = WorkerTeamTaskSpec(
        title="Run Parent Acceptance Validation",
        goal="Run the parent acceptance tests.",
        owned_paths=["pkg"],
        acceptance_criteria=["parent tests pass"],
        test_expectations=["pytest specs"],
        dependencies=["Docs follow-up"],
        metadata={"validation_scope": "parent", "verification_only": True},
    )
    first_id, docs_id, cleanup_id, validation_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[implementation, docs, cleanup, parent_validation],
    )
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        {
            "changed_files": ["pkg/module.py"],
            "test_status": "passed",
            "tests_run": ["pytest specs"],
            "acceptance_criteria_coverage": ["parent behavior works"],
        },
        created_by="test",
        project_id=get_task(conn, task_id)["project_id"],
        task_id=task_id,
    )
    complete_worker_team_task(conn, config, worker_team_task_id=first_id, status="succeeded", result_ref=result_ref)
    complete_worker_team_task(conn, config, worker_team_task_id=docs_id, status="succeeded")
    complete_worker_team_task(conn, config, worker_team_task_id=cleanup_id, status="succeeded")

    ready = list_ready_worker_team_tasks(conn, team_id, config=config)

    assert ready[0]["id"] == validation_id


def test_ready_worker_team_tasks_do_not_prioritize_parent_validation_with_incomplete_acceptance_coverage(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Build feature",
        acceptance_criteria=["code works", "docs are updated"],
    )
    team_id = create_worker_team(conn, config, task_id=task_id)
    first_id, second_id, validation_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Implementation slice",
                goal="Implement code.",
                owned_paths=["pkg"],
                acceptance_criteria=["code works"],
                test_expectations=["pytest specs"],
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Docs follow-up",
                goal="Document the feature.",
                owned_paths=["README.md"],
                acceptance_criteria=["docs are updated"],
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Run the parent acceptance tests.",
                owned_paths=["pkg", "README.md"],
                acceptance_criteria=["parent tests pass"],
                test_expectations=["pytest specs"],
                dependencies=["Docs follow-up"],
                metadata={"validation_scope": "parent", "verification_only": True},
            ),
        ],
    )
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        {
            "changed_files": ["pkg/module.py"],
            "test_status": "passed",
            "tests_run": ["pytest specs"],
            "acceptance_criteria_coverage": ["code works"],
        },
        created_by="test",
        project_id=get_task(conn, task_id)["project_id"],
        task_id=task_id,
    )
    complete_worker_team_task(conn, config, worker_team_task_id=first_id, status="succeeded", result_ref=result_ref)

    ready = list_ready_worker_team_tasks(conn, team_id, config=config)

    assert [task["id"] for task in ready] == [second_id]
    assert validation_id not in [task["id"] for task in ready]


def test_capped_decomposition_appends_parent_validation_after_implementation_slices(conn, config):
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "pkg",
        "Build feature",
        acceptance_criteria=["code works", "docs are updated"],
    )
    conn.execute("UPDATE tasks SET test_expectations = ? WHERE id = ?", ('["pytest specs"]', task_id))
    conn.commit()
    team_id = create_worker_team(conn, config, task_id=task_id)
    first_id, second_id = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Code slice",
                goal="Implement code.",
                owned_paths=["pkg"],
                acceptance_criteria=["code works"],
                metadata={
                    "validation_scope": "deferred_parent",
                    "parent_validation_needed": True,
                    "parent_validation_dependencies": ["Code slice", "Docs slice"],
                },
            ),
            WorkerTeamTaskSpec(
                title="Docs slice",
                goal="Document the feature.",
                owned_paths=["pkg"],
                acceptance_criteria=["docs are updated"],
                metadata={
                    "validation_scope": "deferred_parent",
                    "parent_validation_needed": True,
                    "parent_validation_dependencies": ["Code slice", "Docs slice"],
                },
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=first_id, status="succeeded")
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        {
            "changed_files": ["pkg/module.py"],
            "test_status": "passed",
            "tests_run": ["pytest specs"],
            "acceptance_criteria_coverage": ["docs are updated"],
        },
        created_by="test",
        project_id=get_task(conn, task_id)["project_id"],
        task_id=task_id,
    )

    record_worker_team_slice_result(
        conn,
        config,
        task_id=task_id,
        worker_team_id=team_id,
        worker_team_task_id=second_id,
        result=WorkerSubloopRunResult(
            worker_subloop_id=None,
            status="succeeded",
            review_ids=[],
            attempt_results=[
                WorkerSubloopAttemptExecutionResult(
                    worker_subloop_id="subloop-1",
                    worker_attempt_id="attempt-1",
                    attempt_status="succeeded",
                    worker_execution=WorkerExecutionResult(
                        worker_run_id="run-1",
                        result_ref=result_ref,
                        model_invocation_ids=[],
                        changed_files=["pkg/module.py"],
                        out_of_scope_changes=[],
                        failures=[],
                        exit_code=0,
                        model="fake-worker",
                    ),
                )
            ],
        ),
        actor="team_lead",
    )

    team_tasks = list_worker_team_tasks(conn, team_id)
    assert [task["title"] for task in team_tasks] == [
        "Code slice",
        "Docs slice",
        "Run Parent Acceptance Validation",
    ]
    assert [task["status"] for task in team_tasks] == ["succeeded", "succeeded", "pending"]
    assert team_tasks[2]["metadata"]["validation_scope"] == "parent"
    assert team_tasks[2]["dependencies"] == ["Code slice", "Docs slice"]
    assert list_ready_worker_team_tasks(conn, team_id, config=config)[0]["id"] == team_tasks[2]["id"]
    assert list_worker_teams(conn, task_id=task_id)[0]["status"] != "succeeded"


def test_passing_parent_validation_supersedes_pending_team_slices(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Build feature")
    team_id = create_worker_team(conn, config, task_id=task_id)
    impl, docs, validation = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Implementation slice",
                goal="Implement the feature.",
                owned_paths=["pkg"],
                acceptance_criteria=["feature works"],
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Docs follow-up",
                goal="Document the feature.",
                owned_paths=["README.md"],
                acceptance_criteria=["docs are updated"],
                metadata={"validation_scope": "deferred_parent"},
            ),
            WorkerTeamTaskSpec(
                title="Run Parent Acceptance Validation",
                goal="Validate parent acceptance.",
                owned_paths=["pkg"],
                acceptance_criteria=["parent tests pass"],
                metadata={"validation_scope": "parent", "verification_only": True},
            ),
        ],
    )
    complete_worker_team_task(conn, config, worker_team_task_id=impl, status="succeeded")
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        {"changed_files": [], "test_status": "passed", "tests_run": ["pytest specs"]},
        created_by="test",
        project_id=get_task(conn, task_id)["project_id"],
        task_id=task_id,
    )

    record_worker_team_slice_result(
        conn,
        config,
        task_id=task_id,
        worker_team_id=team_id,
        worker_team_task_id=validation,
        result=WorkerSubloopRunResult(
            worker_subloop_id=None,
            status="succeeded",
            review_ids=[],
            attempt_results=[
                WorkerSubloopAttemptExecutionResult(
                    worker_subloop_id="subloop-1",
                    worker_attempt_id="attempt-1",
                    attempt_status="succeeded",
                    worker_execution=WorkerExecutionResult(
                        worker_run_id="run-1",
                        result_ref=result_ref,
                        model_invocation_ids=[],
                        changed_files=[],
                        out_of_scope_changes=[],
                        failures=[],
                        exit_code=0,
                        model="fake-worker",
                    ),
                )
            ],
        ),
        actor="team_lead",
    )

    team_tasks = list_worker_team_tasks(conn, team_id)
    assert [task["status"] for task in team_tasks] == ["succeeded", "skipped", "succeeded"]
    assert team_tasks[1]["blocker"] == "superseded by passing parent validation"
    assert list_worker_teams(conn, task_id=task_id)[0]["status"] == "succeeded"


def test_same_slice_continuation_success_completes_team_with_skipped_original(conn, config):
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Repair compact task")
    team_id = create_worker_team(conn, config, task_id=task_id)
    original, continuation = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(title="Original slice", goal="Implement first.", owned_paths=["pkg"], acceptance_criteria=["fixed"]),
            WorkerTeamTaskSpec(
                title="Original slice continuation",
                goal="Repair first.",
                owned_paths=["pkg"],
                acceptance_criteria=["fixed"],
                metadata={"continued_from_worker_team_task_id": "original"},
            ),
        ],
    )
    complete_worker_team_task(
        conn,
        config,
        worker_team_task_id=original,
        status="skipped",
        blocker="continued by same-slice worker-team parent review",
    )
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        {"changed_files": ["pkg/module.py"], "test_status": "passed", "tests_run": ["pytest specs"]},
        created_by="test",
        project_id=get_task(conn, task_id)["project_id"],
        task_id=task_id,
    )

    record_worker_team_slice_result(
        conn,
        config,
        task_id=task_id,
        worker_team_id=team_id,
        worker_team_task_id=continuation,
        result=WorkerSubloopRunResult(
            worker_subloop_id=None,
            status="succeeded",
            review_ids=[],
            attempt_results=[
                WorkerSubloopAttemptExecutionResult(
                    worker_subloop_id="subloop-1",
                    worker_attempt_id="attempt-1",
                    attempt_status="succeeded",
                    worker_execution=WorkerExecutionResult(
                        worker_run_id="run-1",
                        result_ref=result_ref,
                        model_invocation_ids=[],
                        changed_files=["pkg/module.py"],
                        out_of_scope_changes=[],
                        failures=[],
                        exit_code=0,
                        model="fake-worker",
                    ),
                )
            ],
        ),
        actor="team_lead",
    )

    assert list_worker_teams(conn, task_id=task_id)[0]["status"] == "succeeded"
    assert get_task(conn, task_id)["status"] == "needs_review"
