from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import uuid
from typing import Any

from ..code_intelligence import assemble_task_context
from ..runtime.config import Config
from ..storage.db import transaction
from ..model_clients.invocation_events import MODEL_INVOCATION_COMPLETED_TOPIC, ModelInvocationStorageSubscriber
from ..monitoring.events import Event, LocalEventBroker
from .git_worktrees import create_git_worktree
from ..model_clients.base import AsyncModelClient, ModelClient, ModelResponse
from ..model_clients.errors import classify_model_response
from .execution_results import ToolTrace, WorkerExecutionResult
from .models import WorkerRunCreate
from .path_expansions import path_expansion_prompt_payload
from .prompting import (
    build_worker_execution_prompt,
    read_worker_system_prompt,
    scope_worker_context_bundle,
    team_task_prompt_scope,
)
from .result_reporting import (
    acceptance_coverage,
    reported_blocker_report,
    reported_deliverables,
    reported_failure_records,
    reported_list,
    reported_no_change_completion,
    reported_path_expansion_requests,
    reported_test_status,
    reported_tool_requests,
    result_notes,
    structured_report_from_response,
    worker_result_from_response,
)
from .result_control import enforce_result_control
from ..review.quality_benchmarks import get_project_regression_benchmarks
from .tool_contracts import MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS, MAX_WORKER_READ_FILE_REQUESTS
from .tool_loop import (
    bound_requests_to_edit_budget,
    count_edit_attempts,
    count_read_file_requests,
    deferred_edit_budget_trace,
    execute_reported_tool_requests,
    execute_reported_tool_requests_async,
)
from ..tracing import TraceContext
from .model_calls import complete_worker_model_with_trace, complete_worker_model_with_trace_async, metadata_text, worker_model_request
from .worker_execution_payloads import (
    context_bundle_payload,
    execution_failure_records,
    execution_failures,
    path_in_scope,
    task_payload,
)
from .worker_execution_storage import (
    attach_model_invocation_ids,
    record_path_expansion_requests,
    submit_execution_result,
)
from .storage.repositories import worker_execution as worker_execution_repo
from .workspace_snapshots import copy_owned_changes_back, snapshot_workspace, workspace_diff
from .workers import create_worker_run, get_worker_run


def execute_worker_task(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    client: ModelClient,
    plan: str | dict[str, Any] | list[Any] | None = None,
    actor: str = "worker",
    started_by: str = "worker",
    metadata: dict[str, Any] | None = None,
    broker: LocalEventBroker | None = None,
    concurrent_owned_paths: list[str] | None = None,
    isolate_worktree: bool = False,
    worktree_base_ref: str = "HEAD",
    enforce_tool_loop: bool = True,
    max_tool_rounds: int = 3,
    trace_context: TraceContext | None = None,
) -> WorkerExecutionResult:
    if max_tool_rounds < 1:
        raise ValueError("max_tool_rounds must be at least 1")
    _ensure_task_context_bundle_available(conn, config, task_id=task_id, actor=actor)
    with transaction(conn):
        worker_run_id = create_worker_run(
            conn,
            config,
            WorkerRunCreate(
                task_id=task_id,
                plan=plan,
                started_by=started_by,
                metadata=metadata or {"mode": "model_execute"},
            ),
            actor=actor,
        )

    run = get_worker_run(conn, worker_run_id)
    task = task_payload(conn, task_id)
    workspace_config = config.with_root(task["repo_path"])
    context_bundle = context_bundle_payload(conn, config, run["context_bundle_id"])
    scoped_context_bundle = scope_worker_context_bundle(context_bundle, task=task, plan=plan)
    tool_policy_task, _ = team_task_prompt_scope(task, plan)
    max_read_file_requests = _max_read_file_requests_for_plan(plan)
    system_prompt = read_worker_system_prompt(config)

    execution_root = workspace_config.root
    worktree = None
    worktree_setup_error: Exception | None = None
    if isolate_worktree:
        try:
            worktree = create_git_worktree(workspace_config, name=f"worker-{worker_run_id}", base_ref=worktree_base_ref)
            execution_root = worktree.path
        except Exception as exc:
            if _can_fallback_from_worktree_setup_error(exc):
                isolate_worktree = False
                execution_root = workspace_config.root
            else:
                worktree_setup_error = exc

    owned_paths = task["owned_paths"]
    initial_workspace = snapshot_workspace(execution_root, capture_paths=owned_paths)
    change_diff: str | None = None
    concurrent_paths = concurrent_owned_paths or []
    path_expansion_state = path_expansion_prompt_payload(conn, task_id)
    observed_changes: list[str] = []
    changed_files: list[str] = []
    out_of_scope_changes: list[str] = []
    direct_edit_failures: list[str] = []
    tool_request_ids: list[str] = []
    tool_failures: list[str] = []
    pending_tool_failures: list[str] = []
    tool_traces: list[ToolTrace] = []
    model_calls: list[tuple[str, ModelResponse, str, TraceContext]] = []
    if worktree_setup_error is not None:
        response = ModelResponse(
            content="",
            exit_code=1,
            stderr=f"{type(worktree_setup_error).__name__}: {worktree_setup_error}",
            model="worker-client",
        )
    else:
        try:
            if enforce_tool_loop:
                changed_file_set: set[str] = set()
                response = ModelResponse(content="", exit_code=1, stderr="worker did not run", model="worker-client")
                model_round = 0
                edit_attempts = 0
                read_file_requests_used = 0
                code_intelligence_used = False
                max_model_rounds = max(max_tool_rounds * 6, 12)
                while model_round < max_model_rounds:
                    model_round += 1
                    prompt = build_worker_execution_prompt(
                        task=task,
                        context_bundle=scoped_context_bundle,
                        plan=plan,
                        enforce_tool_loop=enforce_tool_loop,
                        repo_regression_benchmarks=get_project_regression_benchmarks(conn, task["project_id"], config=config),
                        path_expansion_state=path_expansion_state,
                        tool_traces=tool_traces,
                        tool_round=model_round,
                        max_tool_rounds=max_tool_rounds,
                        edit_attempts_used=edit_attempts,
                        read_file_requests_used=read_file_requests_used,
                        max_read_file_requests=max_read_file_requests,
                        model_timeout_seconds=_model_timeout_seconds(metadata),
                    )
                    before = snapshot_workspace(execution_root)
                    before_root = snapshot_workspace(workspace_config.root) if isolate_worktree else None
                    request = worker_model_request(
                        system_prompt,
                        prompt,
                        execution_root,
                        task_id=task_id,
                        worker_run_id=worker_run_id,
                        isolate_worktree=isolate_worktree,
                        tool_round=model_round,
                        model_timeout_seconds=_model_timeout_seconds(metadata),
                    )
                    response, invocation_id, invocation_context = complete_worker_model_with_trace(
                        conn,
                        client,
                        request,
                        project_id=run["project_id"],
                        task_id=task_id,
                        worker_run_id=worker_run_id,
                        worker_team_id=metadata_text(metadata, "worker_team_id"),
                        worker_team_task_id=metadata_text(metadata, "worker_team_task_id"),
                        actor=actor,
                        trace_context=trace_context,
                    )
                    model_calls.append((prompt, response, invocation_id, invocation_context))
                    after = snapshot_workspace(execution_root)

                    observed_changes = after.changed_paths(before)
                    unexpected_root_changes = _unexpected_root_changes(
                        workspace_config.root,
                        before_root=before_root,
                    )
                    if unexpected_root_changes:
                        direct_edit_failures = [
                            "worker modified project root outside isolated worktree: "
                            + ", ".join(unexpected_root_changes)
                        ]
                        out_of_scope_changes = [
                            path
                            for path in unexpected_root_changes
                            if not path_in_scope(path, owned_paths) and not path_in_scope(path, concurrent_paths)
                        ]
                        changed_files = []
                        break
                    if observed_changes:
                        direct_edit_failures = [
                            "worker modified workspace directly instead of using supervised tool requests: "
                            + ", ".join(observed_changes)
                        ]
                        out_of_scope_changes = [
                            path
                            for path in observed_changes
                            if not path_in_scope(path, owned_paths) and not path_in_scope(path, concurrent_paths)
                        ]
                        changed_files = []
                        break
                    if response.exit_code != 0:
                        break

                    requests = reported_tool_requests(response.content)
                    if not requests:
                        tool_failures.extend(pending_tool_failures)
                        pending_tool_failures = []
                        empty_request_result = worker_result_from_response(response.content)
                        if (
                            not tool_request_ids
                            and reported_blocker_report(empty_request_result) is None
                            and not reported_no_change_completion(empty_request_result)
                        ):
                            tool_failures.append("worker output did not include supervised tool requests")
                        break
                    executable_requests, deferred_count = bound_requests_to_edit_budget(
                        requests,
                        remaining_edit_attempts=max_tool_rounds - edit_attempts,
                    )
                    if not executable_requests:
                        tool_failures.extend(pending_tool_failures)
                        pending_tool_failures = []
                        tool_failures.append("worker edit attempt limit reached before completion")
                        break
                    executable_edit_attempts = count_edit_attempts(executable_requests)
                    executable_read_file_requests = count_read_file_requests(executable_requests)
                    if read_file_requests_used + executable_read_file_requests > max_read_file_requests:
                        tool_failures.extend(pending_tool_failures)
                        pending_tool_failures = []
                        tool_failures.append(
                            "worker read_file request limit reached; use code_intelligence_query or request narrower decomposition"
                        )
                        break

                    before_tools = snapshot_workspace(workspace_config.root)
                    batch_ids, batch_failures, batch_traces = execute_reported_tool_requests(
                        conn,
                        config,
                        workspace_config=workspace_config,
                        task=tool_policy_task,
                        requests=executable_requests,
                        actor=actor,
                        code_intelligence_used=code_intelligence_used,
                    )
                    edit_attempts += executable_edit_attempts
                    read_file_requests_used += executable_read_file_requests
                    tool_request_ids.extend(batch_ids)
                    if batch_failures:
                        pending_tool_failures = batch_failures
                    else:
                        pending_tool_failures = []
                    tool_traces.extend(batch_traces)
                    code_intelligence_used = code_intelligence_used or any(
                        trace.tool_name == "code_intelligence_query"
                        and trace.status == "succeeded"
                        and trace.exit_code == 0
                        for trace in batch_traces
                    )
                    if deferred_count:
                        tool_traces.append(
                            deferred_edit_budget_trace(
                                deferred_count,
                                remaining_edit_attempts=max_tool_rounds - edit_attempts,
                            )
                        )
                        pending_tool_failures.append(
                            f"{deferred_count} supervised tool request(s) deferred after the edit budget was exhausted"
                        )
                    after_tools = snapshot_workspace(workspace_config.root)
                    changed_file_set.update(
                        path for path in after_tools.changed_paths(before_tools) if path_in_scope(path, owned_paths)
                    )
                    changed_files = sorted(changed_file_set)
                    if any(trace.blocking for trace in batch_traces):
                        tool_failures.extend(pending_tool_failures)
                        pending_tool_failures = []
                        break
                else:
                    tool_failures.extend(pending_tool_failures)
                    pending_tool_failures = []
                    tool_failures.append("worker tool loop reached max model rounds before completion")
            else:
                prompt = build_worker_execution_prompt(
                    task=task,
                    context_bundle=scoped_context_bundle,
                    plan=plan,
                    enforce_tool_loop=enforce_tool_loop,
                    repo_regression_benchmarks=get_project_regression_benchmarks(conn, task["project_id"], config=config),
                    path_expansion_state=path_expansion_state,
                    model_timeout_seconds=_model_timeout_seconds(metadata),
                )
                before = snapshot_workspace(execution_root)
                before_root = snapshot_workspace(workspace_config.root) if isolate_worktree else None
                request = worker_model_request(
                    system_prompt,
                    prompt,
                    execution_root,
                    task_id=task_id,
                    worker_run_id=worker_run_id,
                    isolate_worktree=isolate_worktree,
                    tool_round=None,
                    model_timeout_seconds=_model_timeout_seconds(metadata),
                )
                response, invocation_id, invocation_context = complete_worker_model_with_trace(
                    conn,
                    client,
                    request,
                    project_id=run["project_id"],
                    task_id=task_id,
                    worker_run_id=worker_run_id,
                    worker_team_id=metadata_text(metadata, "worker_team_id"),
                    worker_team_task_id=metadata_text(metadata, "worker_team_task_id"),
                    actor=actor,
                    trace_context=trace_context,
                )
                model_calls.append((prompt, response, invocation_id, invocation_context))
                after = snapshot_workspace(execution_root)

                observed_changes = after.changed_paths(before)
                unexpected_root_changes = _unexpected_root_changes(
                    workspace_config.root,
                    before_root=before_root,
                )
                if unexpected_root_changes:
                    direct_edit_failures = [
                        "worker modified project root outside isolated worktree: "
                        + ", ".join(unexpected_root_changes)
                    ]
                    observed_changes = []
                changed_files = [path for path in observed_changes if path_in_scope(path, owned_paths)]
                out_of_scope_changes = [
                    path
                    for path in observed_changes
                    if not path_in_scope(path, owned_paths) and not path_in_scope(path, concurrent_paths)
                ]
                if isolate_worktree and changed_files:
                    copy_owned_changes_back(
                        source_root=execution_root,
                        target_root=workspace_config.root,
                        changed_files=changed_files,
                    )
        finally:
            change_diff = workspace_diff(initial_workspace, snapshot_workspace(execution_root, capture_paths=owned_paths))
            if worktree is not None:
                worktree.remove(workspace_config)
    reported_result = worker_result_from_response(response.content)
    base_failures = (
        execution_failures(
            response.exit_code,
            changed_files,
            out_of_scope_changes,
            reported_result=reported_result,
        )
        + direct_edit_failures
        + tool_failures
    )
    tests_run = reported_list(reported_result, "tests_run")
    reported_acceptance_coverage = reported_list(reported_result, "acceptance_criteria_coverage")
    controlled_result = enforce_result_control(
        changed_files=changed_files,
        deliverables=reported_deliverables(reported_result),
    )
    failures = base_failures + controlled_result.failures
    test_status = reported_test_status(reported_result, failures)
    deliverables = controlled_result.deliverables
    path_expansion_requests = reported_path_expansion_requests(reported_result)
    reported_failures = reported_list(reported_result, "failures")
    all_failures = failures + reported_failures
    failure_records = execution_failure_records(
        response.exit_code,
        out_of_scope_changes,
        direct_edit_failures=direct_edit_failures,
        tool_traces=tool_traces,
        result_control_failures=controlled_result.failures,
        reported_failures=reported_failures,
    )
    failure_records.extend(reported_failure_records(reported_result))

    invocation_broker = broker or LocalEventBroker()
    subscriber = ModelInvocationStorageSubscriber(conn, config, actor="worker_executor")
    subscription = invocation_broker.subscribe(MODEL_INVOCATION_COMPLETED_TOPIC, subscriber.handle)
    with transaction(conn):
        try:
            fallback_invocation_id = str(uuid.uuid4())
            fallback_context = TraceContext(project_id=run["project_id"], task_id=task_id).with_worker_run(
                worker_run_id
            ).with_model_invocation(fallback_invocation_id)
            for prompt, model_response, invocation_id, invocation_context in model_calls or [
                ("", response, fallback_invocation_id, fallback_context)
            ]:
                model_error = classify_model_response(model_response)
                invocation_broker.publish(
                    Event(
                        topic=MODEL_INVOCATION_COMPLETED_TOPIC,
                        payload={
                            "project_id": run["project_id"],
                            "task_id": task_id,
                            "role": "general_software_engineer",
                            "model": model_response.model,
                            "exit_code": model_response.exit_code,
                            "error_class": model_error.error_class,
                            "retryable": model_error.retryable,
                            "resolution_strategy": model_error.resolution_strategy,
                            "prompt": {"system_prompt": system_prompt, "prompt": prompt},
                            "output": model_response.content,
                            "stderr": model_response.stderr,
                            "token_usage": model_response.token_usage,
                            "model_invocation_id": invocation_id,
                            "trace_context": invocation_context,
                            "metadata": {
                                "worker_run_id": worker_run_id,
                                "model_error_reason": model_error.reason,
                            },
                        },
                    )
                )
        finally:
            invocation_broker.unsubscribe(subscription)
        attach_model_invocation_ids(conn, worker_run_id, subscriber.invocation_ids)
        record_path_expansion_requests(
            conn,
            config,
            worker_run_id=worker_run_id,
            task_id=task_id,
            requests=path_expansion_requests,
            actor=actor,
        )
        result_ref = submit_execution_result(
            conn,
            config,
            worker_run_id=worker_run_id,
            changed_files=changed_files,
            diff=change_diff,
            tool_request_ids=tool_request_ids,
            tests_run=tests_run,
            test_status=test_status,
            failures=all_failures,
            failure_records=failure_records,
            acceptance_criteria_coverage=reported_acceptance_coverage
            or acceptance_coverage(task, changed_files, all_failures),
            deliverables=deliverables,
            path_expansion_requests=path_expansion_requests,
            notes=result_notes(response.content, reported_result),
            blocker_report=reported_blocker_report(reported_result),
            structured_report=structured_report_from_response(response.content),
            actor=actor,
        )

    return WorkerExecutionResult(
        worker_run_id=worker_run_id,
        result_ref=result_ref,
        model_invocation_ids=subscriber.invocation_ids,
        changed_files=changed_files,
        out_of_scope_changes=out_of_scope_changes,
        failures=all_failures,
        exit_code=response.exit_code,
        model=response.model,
    )


async def execute_worker_task_async(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    client: ModelClient | AsyncModelClient,
    plan: str | dict[str, Any] | list[Any] | None = None,
    actor: str = "worker",
    started_by: str = "worker",
    metadata: dict[str, Any] | None = None,
    broker: LocalEventBroker | None = None,
    concurrent_owned_paths: list[str] | None = None,
    isolate_worktree: bool = False,
    worktree_base_ref: str = "HEAD",
    enforce_tool_loop: bool = False,
    max_tool_rounds: int = 3,
    trace_context: TraceContext | None = None,
) -> WorkerExecutionResult:
    """Async worker execution entry point."""

    if max_tool_rounds < 1:
        raise ValueError("max_tool_rounds must be at least 1")
    _ensure_task_context_bundle_available(conn, config, task_id=task_id, actor=actor)
    with transaction(conn):
        worker_run_id = create_worker_run(
            conn,
            config,
            WorkerRunCreate(
                task_id=task_id,
                plan=plan,
                started_by=started_by,
                metadata=metadata or {"mode": "async_model_execute"},
            ),
            actor=actor,
        )

    run = get_worker_run(conn, worker_run_id)
    task = task_payload(conn, task_id)
    workspace_config = config.with_root(task["repo_path"])
    context_bundle = context_bundle_payload(conn, config, run["context_bundle_id"])
    scoped_context_bundle = scope_worker_context_bundle(context_bundle, task=task, plan=plan)
    tool_policy_task, _ = team_task_prompt_scope(task, plan)
    max_read_file_requests = _max_read_file_requests_for_plan(plan)
    system_prompt = read_worker_system_prompt(config)

    execution_root = workspace_config.root
    worktree = None
    worktree_setup_error: Exception | None = None
    if isolate_worktree:
        try:
            worktree = create_git_worktree(workspace_config, name=f"worker-{worker_run_id}", base_ref=worktree_base_ref)
            execution_root = worktree.path
        except Exception as exc:
            if _can_fallback_from_worktree_setup_error(exc):
                isolate_worktree = False
                execution_root = workspace_config.root
            else:
                worktree_setup_error = exc

    owned_paths = task["owned_paths"]
    initial_workspace = snapshot_workspace(execution_root, capture_paths=owned_paths)
    change_diff: str | None = None
    concurrent_paths = concurrent_owned_paths or []
    path_expansion_state = path_expansion_prompt_payload(conn, task_id)
    observed_changes: list[str] = []
    changed_files: list[str] = []
    out_of_scope_changes: list[str] = []
    direct_edit_failures: list[str] = []
    tool_request_ids: list[str] = []
    tool_failures: list[str] = []
    pending_tool_failures: list[str] = []
    tool_traces: list[ToolTrace] = []
    model_calls: list[tuple[str, ModelResponse, str, TraceContext]] = []
    if worktree_setup_error is not None:
        response = ModelResponse(
            content="",
            exit_code=1,
            stderr=f"{type(worktree_setup_error).__name__}: {worktree_setup_error}",
            model="worker-client",
        )
    else:
        try:
            if enforce_tool_loop:
                changed_file_set: set[str] = set()
                response = ModelResponse(content="", exit_code=1, stderr="worker did not run", model="worker-client")
                model_round = 0
                edit_attempts = 0
                read_file_requests_used = 0
                code_intelligence_used = False
                max_model_rounds = max(max_tool_rounds * 6, 12)
                while model_round < max_model_rounds:
                    model_round += 1
                    prompt = build_worker_execution_prompt(
                        task=task,
                        context_bundle=scoped_context_bundle,
                        plan=plan,
                        enforce_tool_loop=enforce_tool_loop,
                        repo_regression_benchmarks=get_project_regression_benchmarks(conn, task["project_id"], config=config),
                        path_expansion_state=path_expansion_state,
                        tool_traces=tool_traces,
                        tool_round=model_round,
                        max_tool_rounds=max_tool_rounds,
                        edit_attempts_used=edit_attempts,
                        read_file_requests_used=read_file_requests_used,
                        max_read_file_requests=max_read_file_requests,
                        model_timeout_seconds=_model_timeout_seconds(metadata),
                    )
                    before = snapshot_workspace(execution_root)
                    before_root = snapshot_workspace(workspace_config.root) if isolate_worktree else None
                    request = worker_model_request(
                        system_prompt,
                        prompt,
                        execution_root,
                        task_id=task_id,
                        worker_run_id=worker_run_id,
                        isolate_worktree=isolate_worktree,
                        tool_round=model_round,
                        model_timeout_seconds=_model_timeout_seconds(metadata),
                    )
                    response, invocation_id, invocation_context = await complete_worker_model_with_trace_async(
                        conn,
                        client,
                        request,
                        project_id=run["project_id"],
                        task_id=task_id,
                        worker_run_id=worker_run_id,
                        worker_team_id=metadata_text(metadata, "worker_team_id"),
                        worker_team_task_id=metadata_text(metadata, "worker_team_task_id"),
                        actor=actor,
                        trace_context=trace_context,
                    )
                    model_calls.append((prompt, response, invocation_id, invocation_context))
                    after = snapshot_workspace(execution_root)

                    observed_changes = after.changed_paths(before)
                    unexpected_root_changes = _unexpected_root_changes(
                        workspace_config.root,
                        before_root=before_root,
                    )
                    if unexpected_root_changes:
                        direct_edit_failures = [
                            "worker modified project root outside isolated worktree: "
                            + ", ".join(unexpected_root_changes)
                        ]
                        out_of_scope_changes = [
                            path
                            for path in unexpected_root_changes
                            if not path_in_scope(path, owned_paths) and not path_in_scope(path, concurrent_paths)
                        ]
                        changed_files = []
                        break
                    if observed_changes:
                        direct_edit_failures = [
                            "worker modified workspace directly instead of using supervised tool requests: "
                            + ", ".join(observed_changes)
                        ]
                        out_of_scope_changes = [
                            path
                            for path in observed_changes
                            if not path_in_scope(path, owned_paths) and not path_in_scope(path, concurrent_paths)
                        ]
                        changed_files = []
                        break
                    if response.exit_code != 0:
                        break

                    requests = reported_tool_requests(response.content)
                    if not requests:
                        tool_failures.extend(pending_tool_failures)
                        pending_tool_failures = []
                        empty_request_result = worker_result_from_response(response.content)
                        if (
                            not tool_request_ids
                            and reported_blocker_report(empty_request_result) is None
                            and not reported_no_change_completion(empty_request_result)
                        ):
                            tool_failures.append("worker output did not include supervised tool requests")
                        break
                    executable_requests, deferred_count = bound_requests_to_edit_budget(
                        requests,
                        remaining_edit_attempts=max_tool_rounds - edit_attempts,
                    )
                    if not executable_requests:
                        tool_failures.extend(pending_tool_failures)
                        pending_tool_failures = []
                        tool_failures.append("worker edit attempt limit reached before completion")
                        break
                    executable_edit_attempts = count_edit_attempts(executable_requests)
                    executable_read_file_requests = count_read_file_requests(executable_requests)
                    if read_file_requests_used + executable_read_file_requests > max_read_file_requests:
                        tool_failures.extend(pending_tool_failures)
                        pending_tool_failures = []
                        tool_failures.append(
                            "worker read_file request limit reached; use code_intelligence_query or request narrower decomposition"
                        )
                        break

                    before_tools = snapshot_workspace(workspace_config.root)
                    batch_ids, batch_failures, batch_traces = await execute_reported_tool_requests_async(
                        conn,
                        config,
                        workspace_config=workspace_config,
                        task=tool_policy_task,
                        requests=executable_requests,
                        actor=actor,
                        code_intelligence_used=code_intelligence_used,
                    )
                    edit_attempts += executable_edit_attempts
                    read_file_requests_used += executable_read_file_requests
                    tool_request_ids.extend(batch_ids)
                    if batch_failures:
                        pending_tool_failures = batch_failures
                    else:
                        pending_tool_failures = []
                    tool_traces.extend(batch_traces)
                    code_intelligence_used = code_intelligence_used or any(
                        trace.tool_name == "code_intelligence_query"
                        and trace.status == "succeeded"
                        and trace.exit_code == 0
                        for trace in batch_traces
                    )
                    if deferred_count:
                        tool_traces.append(
                            deferred_edit_budget_trace(
                                deferred_count,
                                remaining_edit_attempts=max_tool_rounds - edit_attempts,
                            )
                        )
                        pending_tool_failures.append(
                            f"{deferred_count} supervised tool request(s) deferred after the edit budget was exhausted"
                        )
                    after_tools = snapshot_workspace(workspace_config.root)
                    changed_file_set.update(
                        path for path in after_tools.changed_paths(before_tools) if path_in_scope(path, owned_paths)
                    )
                    changed_files = sorted(changed_file_set)
                    if any(trace.blocking for trace in batch_traces):
                        tool_failures.extend(pending_tool_failures)
                        pending_tool_failures = []
                        break
                else:
                    tool_failures.extend(pending_tool_failures)
                    pending_tool_failures = []
                    tool_failures.append("worker tool loop reached max model rounds before completion")
            else:
                prompt = build_worker_execution_prompt(
                    task=task,
                    context_bundle=scoped_context_bundle,
                    plan=plan,
                    enforce_tool_loop=False,
                    repo_regression_benchmarks=get_project_regression_benchmarks(conn, task["project_id"], config=config),
                    path_expansion_state=path_expansion_state,
                    model_timeout_seconds=_model_timeout_seconds(metadata),
                )
                before = snapshot_workspace(execution_root)
                before_root = snapshot_workspace(workspace_config.root) if isolate_worktree else None
                request = worker_model_request(
                    system_prompt,
                    prompt,
                    execution_root,
                    task_id=task_id,
                    worker_run_id=worker_run_id,
                    isolate_worktree=isolate_worktree,
                    tool_round=None,
                    model_timeout_seconds=_model_timeout_seconds(metadata),
                )
                response, invocation_id, invocation_context = await complete_worker_model_with_trace_async(
                    conn,
                    client,
                    request,
                    project_id=run["project_id"],
                    task_id=task_id,
                    worker_run_id=worker_run_id,
                    worker_team_id=metadata_text(metadata, "worker_team_id"),
                    worker_team_task_id=metadata_text(metadata, "worker_team_task_id"),
                    actor=actor,
                    trace_context=trace_context,
                )
                model_calls.append((prompt, response, invocation_id, invocation_context))
                after = snapshot_workspace(execution_root)

                observed_changes = after.changed_paths(before)
                unexpected_root_changes = _unexpected_root_changes(
                    workspace_config.root,
                    before_root=before_root,
                )
                if unexpected_root_changes:
                    direct_edit_failures = [
                        "worker modified project root outside isolated worktree: "
                        + ", ".join(unexpected_root_changes)
                    ]
                    observed_changes = []
                changed_files = [path for path in observed_changes if path_in_scope(path, owned_paths)]
                out_of_scope_changes = [
                    path
                    for path in observed_changes
                    if not path_in_scope(path, owned_paths) and not path_in_scope(path, concurrent_paths)
                ]
                if isolate_worktree and changed_files:
                    copy_owned_changes_back(
                        source_root=execution_root,
                        target_root=workspace_config.root,
                        changed_files=changed_files,
                    )
        finally:
            change_diff = workspace_diff(initial_workspace, snapshot_workspace(execution_root, capture_paths=owned_paths))
            if worktree is not None:
                worktree.remove(workspace_config)

    reported_result = worker_result_from_response(response.content)
    base_failures = (
        execution_failures(
            response.exit_code,
            changed_files,
            out_of_scope_changes,
            reported_result=reported_result,
        )
        + direct_edit_failures
        + tool_failures
    )
    tests_run = reported_list(reported_result, "tests_run")
    reported_acceptance_coverage = reported_list(reported_result, "acceptance_criteria_coverage")
    controlled_result = enforce_result_control(
        changed_files=changed_files,
        deliverables=reported_deliverables(reported_result),
    )
    failures = base_failures + controlled_result.failures
    test_status = reported_test_status(reported_result, failures)
    deliverables = controlled_result.deliverables
    path_expansion_requests = reported_path_expansion_requests(reported_result)
    reported_failures = reported_list(reported_result, "failures")
    all_failures = failures + reported_failures
    failure_records = execution_failure_records(
        response.exit_code,
        out_of_scope_changes,
        direct_edit_failures=direct_edit_failures,
        tool_traces=tool_traces,
        result_control_failures=controlled_result.failures,
        reported_failures=reported_failures,
    )
    failure_records.extend(reported_failure_records(reported_result))

    invocation_broker = broker or LocalEventBroker()
    subscriber = ModelInvocationStorageSubscriber(conn, config, actor="worker_executor")
    subscription = invocation_broker.subscribe(MODEL_INVOCATION_COMPLETED_TOPIC, subscriber.handle)
    with transaction(conn):
        try:
            fallback_invocation_id = str(uuid.uuid4())
            fallback_context = TraceContext(project_id=run["project_id"], task_id=task_id).with_worker_run(
                worker_run_id
            ).with_model_invocation(fallback_invocation_id)
            for prompt, model_response, invocation_id, invocation_context in model_calls or [
                ("", response, fallback_invocation_id, fallback_context)
            ]:
                model_error = classify_model_response(model_response)
                invocation_broker.publish(
                    Event(
                        topic=MODEL_INVOCATION_COMPLETED_TOPIC,
                        payload={
                            "project_id": run["project_id"],
                            "task_id": task_id,
                            "role": "general_software_engineer",
                            "model": model_response.model,
                            "exit_code": model_response.exit_code,
                            "error_class": model_error.error_class,
                            "retryable": model_error.retryable,
                            "resolution_strategy": model_error.resolution_strategy,
                            "prompt": {"system_prompt": system_prompt, "prompt": prompt},
                            "output": model_response.content,
                            "stderr": model_response.stderr,
                            "token_usage": model_response.token_usage,
                            "model_invocation_id": invocation_id,
                            "trace_context": invocation_context,
                            "metadata": {
                                "worker_run_id": worker_run_id,
                                "model_error_reason": model_error.reason,
                                "execution_mode": "async",
                            },
                        },
                    )
                )
        finally:
            invocation_broker.unsubscribe(subscription)
        attach_model_invocation_ids(conn, worker_run_id, subscriber.invocation_ids)
        record_path_expansion_requests(
            conn,
            config,
            worker_run_id=worker_run_id,
            task_id=task_id,
            requests=path_expansion_requests,
            actor=actor,
        )
        result_ref = submit_execution_result(
            conn,
            config,
            worker_run_id=worker_run_id,
            changed_files=changed_files,
            diff=change_diff,
            tool_request_ids=tool_request_ids,
            tests_run=tests_run,
            test_status=test_status,
            failures=all_failures,
            failure_records=failure_records,
            acceptance_criteria_coverage=reported_acceptance_coverage
            or acceptance_coverage(task, changed_files, all_failures),
            deliverables=deliverables,
            path_expansion_requests=path_expansion_requests,
            notes=result_notes(response.content, reported_result),
            blocker_report=reported_blocker_report(reported_result),
            structured_report=structured_report_from_response(response.content),
            actor=actor,
        )

    return WorkerExecutionResult(
        worker_run_id=worker_run_id,
        result_ref=result_ref,
        model_invocation_ids=subscriber.invocation_ids,
        changed_files=changed_files,
        out_of_scope_changes=out_of_scope_changes,
        failures=all_failures,
        exit_code=response.exit_code,
        model=response.model,
    )


def _ensure_task_context_bundle_available(
    conn: DatabaseConnection,
    config: Config,
    *,
    task_id: str,
    actor: str,
) -> None:
    task = worker_execution_repo.get_task(conn, task_id)
    if task is None:
        raise ValueError(f"task not found: {task_id}")
    context_bundle_id = task["context_bundle_id"]
    if not context_bundle_id:
        assemble_task_context(conn, config, task_id, actor=actor)
        return
    try:
        context_bundle_payload(conn, config, context_bundle_id)
    except FileNotFoundError:
        assemble_task_context(conn, config, task_id, actor=actor)


def _can_fallback_from_worktree_setup_error(error: Exception) -> bool:
    return "git worktree isolation requires the project root to be inside a git repository" in str(error)


def _unexpected_root_changes(root: Path, *, before_root: Any) -> list[str]:
    if before_root is None:
        return []
    return snapshot_workspace(root).changed_paths(before_root)


def _max_read_file_requests_for_plan(plan: str | dict[str, Any] | list[Any] | None) -> int:
    if not isinstance(plan, dict):
        return MAX_WORKER_READ_FILE_REQUESTS
    budget = plan.get("worker_effort_budget")
    if not isinstance(budget, dict):
        return MAX_WORKER_READ_FILE_REQUESTS
    explicit = budget.get("max_read_file_requests")
    if isinstance(explicit, int) and not isinstance(explicit, bool) and explicit > 0:
        return explicit
    if budget.get("estimated_writes") == 0:
        return MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS
    return MAX_WORKER_READ_FILE_REQUESTS


def _model_timeout_seconds(metadata: dict[str, Any] | None) -> float:
    if isinstance(metadata, dict):
        value = metadata.get("model_timeout_seconds")
        if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
            return float(value)
    return 300.0
