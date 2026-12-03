from __future__ import annotations

from asec.storage.types import DatabaseConnection

import sqlite3
import inspect
import json
import shlex
import uuid
from pathlib import Path
from typing import Any

from ..code_intelligence import assemble_task_context
from ..runtime.config import Config
from ..storage.db import transaction
from ..model_clients.invocation_events import MODEL_INVOCATION_COMPLETED_TOPIC, ModelInvocationStorageSubscriber
from ..monitoring.events import Event, LocalEventBroker
from .git_worktrees import create_git_worktree
from ..model_clients.base import ModelClient, ModelResponse
from ..model_clients.errors import classify_model_response
from .execution_results import ToolTrace, WorkerExecutionResult
from .models import WorkerRunCreate
from .path_expansions import path_expansion_prompt_payload
from .prompting import (
    build_worker_execution_prompt,
    read_worker_system_prompt,
    scope_worker_context_bundle,
)
from .result_reporting import (
    acceptance_coverage,
    reported_acceptance_coverage,
    reported_blocker_report,
    reported_deliverables,
    reported_failure_records,
    reported_list,
    reported_no_change_completion,
    reported_path_expansion_requests,
    reported_test_status,
    reported_tool_requests,
    reported_validation_obligations,
    result_notes,
    structured_report_from_response,
    worker_result_from_response,
)
from .result_control import ControlledWorkerResult, enforce_result_control
from ..review.quality_benchmarks import get_project_regression_benchmarks
from .tool_contracts import (
    MAX_READ_ONLY_ANALYSIS_READ_FILE_REQUESTS,
    MAX_SERIAL_WORKER_READ_FILE_REQUESTS,
    MAX_WORKER_READ_FILE_REQUESTS,
)
from .tool_loop import (
    bound_requests_to_edit_budget,
    count_edit_attempts,
    count_read_file_requests,
    deferred_edit_budget_trace,
    execute_reported_tool_requests,
)
from ..tracing import TraceContext
from .model_calls import complete_worker_model_with_trace_async, worker_model_request
from .worker_execution_payloads import (
    context_bundle_payload,
    execution_failure_records,
    execution_failures,
    path_in_scope,
    task_payload,
)
from .worker_execution_context import (
    failed_test_changed_file_context_traces as _failed_test_changed_file_context_traces,
    failed_test_file_context_traces as _failed_test_file_context_traces,
    has_failed_test_trace as _has_failed_test_trace,
    has_terminal_blocking_trace as _has_terminal_blocking_trace,
    inline_small_file_context as _inline_small_file_context,
    is_direct_small_task_execution as _is_direct_small_task_execution,
    is_successful_edit_trace as _is_successful_edit_trace,
    is_successful_test_trace as _is_successful_test_trace,
    trace_command as _trace_command,
)
from .worker_execution_storage import (
    attach_model_invocation_ids,
    record_path_expansion_requests,
    submit_execution_result,
)
from .storage.repositories import worker_execution as worker_execution_repo
from .workspace_snapshots import copy_owned_changes_back, snapshot_workspace, workspace_diff
from .workers import create_worker_run, get_worker_run


async def execute_worker_task_async(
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
    system_prompt_override: str | None = None,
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
    tool_policy_task = task
    serial_decision_graph_run = _is_serial_decision_graph_run(metadata)
    max_read_file_requests = _max_read_file_requests_for_plan(plan)
    if serial_decision_graph_run:
        max_read_file_requests = max(max_read_file_requests, MAX_SERIAL_WORKER_READ_FILE_REQUESTS)
    small_task_mode = serial_decision_graph_run or _is_direct_small_task_execution(
        task=task,
        execution_metadata=metadata,
    )
    inline_file_context = _inline_small_file_context(
        workspace_config.root,
        scoped_context_bundle,
        task=task,
        execution_metadata=metadata,
    )
    system_prompt = system_prompt_override if system_prompt_override is not None else read_worker_system_prompt(config)

    execution_root = workspace_config.root
    worktree = None
    worktree_setup_error: Exception | None = None
    if isolate_worktree:
        try:
            worktree = await create_git_worktree(workspace_config, name=f"worker-{worker_run_id}", base_ref=worktree_base_ref)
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
    model_calls: list[tuple[str, ModelResponse, str, TraceContext, int | None, dict[str, str]]] = []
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
                code_intelligence_used = serial_decision_graph_run
                max_model_rounds = max_tool_rounds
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
                        small_task_mode=small_task_mode,
                        inline_file_context=inline_file_context,
                        allow_context_reads=serial_decision_graph_run,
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
                        model_heartbeat_seconds=_model_heartbeat_seconds(metadata),
                        task_description=_task_model_selection_text(task),
                        available_models=_available_models_from_metadata(metadata),
                    )
                    response, invocation_id, invocation_context = await complete_worker_model_with_trace_async(
                        conn,
                        config,
                        client,
                        request,
                        project_id=run["project_id"],
                        task_id=task_id,
                        worker_run_id=worker_run_id,
                        actor=actor,
                        trace_context=trace_context,
                    )
                    model_calls.append(
                        (prompt, response, invocation_id, invocation_context, model_round, request.metadata)
                    )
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
                    maybe_tool_batch = execute_reported_tool_requests(
                        conn,
                        config,
                        workspace_config=workspace_config,
                        task=tool_policy_task,
                        requests=executable_requests,
                        actor=actor,
                        code_intelligence_used=code_intelligence_used,
                        allow_context_reads=serial_decision_graph_run,
                        allow_test_failure_reads=_has_failed_test_trace(tool_traces),
                        trace_context=trace_context,
                    )
                    if inspect.isawaitable(maybe_tool_batch):
                        maybe_tool_batch = await maybe_tool_batch
                    batch_ids, batch_failures, batch_traces = maybe_tool_batch
                    edit_attempts += executable_edit_attempts
                    read_file_requests_used += executable_read_file_requests
                    tool_request_ids.extend(batch_ids)
                    if batch_failures:
                        pending_tool_failures = batch_failures
                    else:
                        pending_tool_failures = []
                    tool_traces.extend(batch_traces)
                    tool_traces.extend(
                        _failed_test_file_context_traces(
                            workspace_config.root,
                            task=task,
                            execution_metadata=metadata,
                            tool_traces=tool_traces,
                        )
                    )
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
                    tool_traces.extend(
                        _failed_test_changed_file_context_traces(
                            workspace_config.root,
                            task=task,
                            execution_metadata=metadata,
                            tool_traces=tool_traces,
                            changed_files=changed_files,
                        )
                    )
                    if _has_terminal_blocking_trace(
                        batch_traces,
                        task=task,
                        execution_metadata=metadata,
                        changed_files=changed_files,
                    ):
                        tool_failures.extend(pending_tool_failures)
                        pending_tool_failures = []
                        break
                    if serial_decision_graph_run and changed_files and not pending_tool_failures:
                        # A serial case does not need a model-authored final
                        # report after an observed edit. Its next owner is the
                        # runtime verifier; keeping the legacy completion
                        # round only adds prompt state and another failure edge.
                        break
                    synthetic_response = _synthetic_small_task_response(
                        response=response,
                        task=task,
                        execution_metadata=metadata,
                        changed_files=changed_files,
                        tool_traces=tool_traces,
                        pending_tool_failures=pending_tool_failures,
                    )
                    if synthetic_response is not None:
                        response = synthetic_response
                        break
                else:
                    final_validation = await _run_final_validation_before_round_cap(
                        conn,
                        config,
                        workspace_config=workspace_config,
                        task=tool_policy_task,
                        changed_files=changed_files,
                        actor=actor,
                        code_intelligence_used=code_intelligence_used,
                        trace_context=trace_context,
                    )
                    if final_validation is not None:
                        final_request_ids, final_failures, final_traces = final_validation
                        tool_request_ids.extend(final_request_ids)
                        tool_traces.extend(final_traces)
                        if not final_failures and any(_is_successful_test_trace(trace) for trace in final_traces):
                            pending_tool_failures = []
                            synthetic_response = _synthetic_small_task_response(
                                response=response,
                                task=task,
                                execution_metadata=metadata,
                                changed_files=changed_files,
                                tool_traces=tool_traces,
                                pending_tool_failures=[],
                                allow_supervisor_validation_completion=True,
                            )
                            if synthetic_response is not None:
                                response = synthetic_response
                            else:
                                tool_failures.extend(pending_tool_failures)
                                pending_tool_failures = []
                                tool_failures.append("worker tool loop reached max_tool_rounds before completion")
                        else:
                            tool_failures.extend(pending_tool_failures)
                            pending_tool_failures = []
                            tool_failures.extend(final_failures)
                            tool_failures.append("worker tool loop reached max_tool_rounds before completion")
                    else:
                        tool_failures.extend(pending_tool_failures)
                        pending_tool_failures = []
                        tool_failures.append("worker tool loop reached max_tool_rounds before completion")

                # A model turn can be the last allowed turn while still
                # containing perfectly valid supervised requests.  Requests
                # are evidence only after the executor has recorded a trace;
                # make one final bounded dispatch attempt before closing a
                # serial case so that a valid final edit cannot become a
                # spurious no-change repair.
                if serial_decision_graph_run:
                    outstanding = _undispatched_tool_requests(response.content, tool_traces)
                    if outstanding:
                        before_tools = snapshot_workspace(workspace_config.root)
                        maybe_tool_batch = execute_reported_tool_requests(
                            conn,
                            config,
                            workspace_config=workspace_config,
                            task=tool_policy_task,
                            requests=outstanding,
                            actor=actor,
                            code_intelligence_used=code_intelligence_used,
                            allow_context_reads=True,
                            allow_test_failure_reads=_has_failed_test_trace(tool_traces),
                            trace_context=trace_context,
                        )
                        if inspect.isawaitable(maybe_tool_batch):
                            maybe_tool_batch = await maybe_tool_batch
                        batch_ids, batch_failures, batch_traces = maybe_tool_batch
                        tool_request_ids.extend(batch_ids)
                        tool_traces.extend(batch_traces)
                        if batch_failures:
                            tool_failures.extend(batch_failures)
                        after_tools = snapshot_workspace(workspace_config.root)
                        changed_file_set.update(
                            path for path in after_tools.changed_paths(before_tools) if path_in_scope(path, owned_paths)
                        )
                        changed_files = sorted(changed_file_set)
                        if changed_files and not batch_failures:
                            # The serial runtime verifies the observed edit next;
                            # a model-turn cap is no longer a worker failure.
                            tool_failures = [
                                failure for failure in tool_failures
                                if failure != "worker tool loop reached max_tool_rounds before completion"
                            ]
                            pending_tool_failures = []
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
                    model_heartbeat_seconds=_model_heartbeat_seconds(metadata),
                    task_description=_task_model_selection_text(task),
                    available_models=_available_models_from_metadata(metadata),
                )
                response, invocation_id, invocation_context = await complete_worker_model_with_trace_async(
                    conn,
                    config,
                    client,
                    request,
                    project_id=run["project_id"],
                    task_id=task_id,
                    worker_run_id=worker_run_id,
                    actor=actor,
                    trace_context=trace_context,
                )
                model_calls.append((prompt, response, invocation_id, invocation_context, None, request.metadata))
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
            final_workspace = snapshot_workspace(execution_root, capture_paths=owned_paths)
            change_diff = workspace_diff(initial_workspace, final_workspace)
            if not changed_files and not direct_edit_failures:
                changed_files = [
                    path
                    for path in final_workspace.changed_paths(initial_workspace)
                    if path_in_scope(path, owned_paths)
                ]
            if worktree is not None:
                await worktree.remove(workspace_config)

    synthetic_response = _synthetic_small_task_response(
        response=response,
        task=task,
        execution_metadata=metadata,
        changed_files=changed_files,
        tool_traces=tool_traces,
        pending_tool_failures=pending_tool_failures,
    )
    if synthetic_response is not None:
        response = synthetic_response
        tool_failures = []
        pending_tool_failures = []
    # A model response is not execution evidence.  If it still contains a
    # request which has no corresponding durable trace, do not let the serial
    # graph mistake that dropped work for a genuine no-change outcome.
    undispatched_requests = _undispatched_tool_requests(response.content, tool_traces)
    if undispatched_requests:
        for request in undispatched_requests:
            summary = f"supervised tool request was not dispatched: {request['tool_name']}"
            tool_failures.append(summary)
            tool_traces.append(
                ToolTrace(
                    request_id=None,
                    tool_name=request["tool_name"],
                    arguments=request["arguments"],
                    working_directory=request["working_directory"],
                    status="failed",
                    exit_code=None,
                    summary=summary,
                    error_class="tool_dispatch_error",
                    blocking=True,
                )
            )
    # A continuation/pivot is one logical repair lineage.  Its validation
    # must see both the edits from this attempt and verified prior edits; a
    # local delta alone can otherwise reject a truthful deliverable claim.
    current_changed_files = list(changed_files)
    lineage_changed_files = _prior_changed_files_from_metadata(metadata)
    changed_files = sorted({*current_changed_files, *lineage_changed_files})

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
    observed_passing_tests = [
        _trace_command(trace)
        for trace in tool_traces
        if _is_successful_test_trace(trace) and _trace_command(trace)
    ]
    tests_run = list(dict.fromkeys([*reported_list(reported_result, "tests_run"), *observed_passing_tests]))
    reported_acceptance = reported_acceptance_coverage(reported_result)
    observed_tests_passed = bool(observed_passing_tests) and not _has_failed_test_trace(tool_traces)
    reported_status = reported_test_status(reported_result, base_failures)
    effective_test_status = "passed" if observed_tests_passed else reported_status
    if _is_serial_decision_graph_run(metadata):
        # The serial runner owns acceptance through its observed diff and
        # declared runtime verifier.  Parent/team validation obligations are
        # competing lifecycle machinery, not additional serial evidence.
        controlled_result = ControlledWorkerResult(
            deliverables=reported_deliverables(reported_result),
            acceptance_criteria_coverage=reported_acceptance,
            validation_obligations=[],
            failures=[],
        )
    else:
        controlled_result = enforce_result_control(
            changed_files=changed_files,
            current_changed_files=current_changed_files,
            deliverables=reported_deliverables(reported_result),
            reported_acceptance_coverage=reported_acceptance,
            allowed_acceptance_criteria=[str(item) for item in tool_policy_task.get("acceptance_criteria", [])],
            reported_validation_obligations=reported_validation_obligations(reported_result),
            # A deferred-parent implementation slice may run a diagnostic command
            # before its dependent slices exist.  It must not be required to prove
            # parent acceptance here; that is the job of the explicit parent
            # validation slice after the team has completed.
            validation_obligations=(
                []
                if _defers_parent_validation(metadata)
                else [item for item in tool_policy_task.get("validation_obligations", []) if isinstance(item, dict)]
            ),
            tests_run=tests_run,
            test_status=effective_test_status,
            strict_acceptance_coverage=_strict_acceptance_coverage_for_plan(plan),
        )
    failures = base_failures + controlled_result.failures
    # Successful supervised test execution is stronger evidence than a model
    # report that may describe stale state from an earlier tool round.
    test_status = "passed" if observed_tests_passed else reported_test_status(reported_result, failures)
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
            fallback_model_calls = [("", response, fallback_invocation_id, fallback_context, None, {})]
            for (
                prompt,
                model_response,
                invocation_id,
                invocation_context,
                tool_round,
                request_metadata,
            ) in model_calls or fallback_model_calls:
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
                                "tool_round": str(tool_round) if tool_round is not None else None,
                                "model_tier": request_metadata.get("model_tier"),
                                "reasoning_effort": request_metadata.get("reasoning_effort"),
                                "selected_model": request_metadata.get("selected_model"),
                                "estimated_prompt_tokens": request_metadata.get("estimated_prompt_tokens"),
                                "model_selection_confidence": request_metadata.get("model_selection_confidence"),
                                "model_selection_score": request_metadata.get("model_selection_score"),
                                "model_selection_reasons": request_metadata.get("model_selection_reasons"),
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
            acceptance_criteria_coverage=controlled_result.acceptance_criteria_coverage
            or acceptance_coverage(task, changed_files, all_failures),
            validation_obligations=controlled_result.validation_obligations,
            deliverables=deliverables,
            path_expansion_requests=path_expansion_requests,
            notes=result_notes(response.content, reported_result),
            blocker_report=reported_blocker_report(reported_result),
            structured_report=structured_report_from_response(response.content),
            metadata={"current_changed_files": current_changed_files, "lineage_changed_files": lineage_changed_files},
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
        tests_run=tests_run,
        test_status=test_status,
    )


def _undispatched_tool_requests(content: str, tool_traces: list[ToolTrace]) -> list[dict[str, Any]]:
    """Return final model requests which produced no durable execution trace."""
    traced = {
        (
            trace.tool_name,
            json.dumps(trace.arguments, sort_keys=True, separators=(",", ":")),
            trace.working_directory,
        )
        for trace in tool_traces
    }
    return [
        request
        for request in reported_tool_requests(content)
        if (
            request["tool_name"],
            json.dumps(request["arguments"], sort_keys=True, separators=(",", ":")),
            request["working_directory"],
        )
        not in traced
    ]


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


def _model_heartbeat_seconds(metadata: dict[str, Any] | None) -> float | None:
    if not isinstance(metadata, dict):
        return None
    value = metadata.get("model_heartbeat_seconds")
    if isinstance(value, int | float) and not isinstance(value, bool) and value > 0:
        return float(value)
    return None


def _available_models_from_metadata(metadata: dict[str, Any] | None) -> dict[str, str]:
    if not isinstance(metadata, dict):
        return {}
    models = {}
    for tier in ("fast", "balanced", "deep"):
        value = metadata.get(f"model_{tier}")
        if isinstance(value, str) and value.strip():
            models[tier] = value.strip()
    return models


def _prior_changed_files_from_metadata(metadata: dict[str, Any] | None) -> list[str]:
    if not isinstance(metadata, dict):
        return []
    if metadata.get("validation_scope") not in {"parent", "deferred_parent"}:
        return []
    values = metadata.get("prior_changed_files")
    if not isinstance(values, list):
        return []
    return [str(path) for path in values if isinstance(path, str) and path.strip()]


def _is_serial_decision_graph_run(metadata: dict[str, Any] | None) -> bool:
    return isinstance(metadata, dict) and isinstance(metadata.get("decision_graph"), dict)


def _defers_parent_validation(metadata: dict[str, Any] | None) -> bool:
    return isinstance(metadata, dict) and metadata.get("validation_scope") == "deferred_parent"


def _strict_acceptance_coverage_for_plan(plan: str | dict[str, Any] | list[Any] | None) -> bool:
    if not isinstance(plan, dict):
        return False
    budget = plan.get("worker_effort_budget")
    if not isinstance(budget, dict):
        return False
    contract = budget.get("validation_contract")
    if not isinstance(contract, dict):
        return False
    owned = contract.get("parent_acceptance_owned")
    return isinstance(owned, list) and any(isinstance(item, str) and item.strip() for item in owned)


async def _run_final_validation_before_round_cap(
    conn: DatabaseConnection,
    config: Config,
    *,
    workspace_config: Config,
    task: dict[str, Any],
    changed_files: list[str],
    actor: str,
    code_intelligence_used: bool,
    trace_context: TraceContext | None,
) -> tuple[list[str], list[str], list[ToolTrace]] | None:
    if not changed_files:
        return None
    requests = _final_validation_requests(task)
    if not requests:
        return None
    maybe_result = execute_reported_tool_requests(
        conn,
        config,
        workspace_config=workspace_config,
        task=task,
        requests=requests,
        actor=actor,
        code_intelligence_used=code_intelligence_used,
        allow_test_failure_reads=True,
        trace_context=trace_context,
    )
    if inspect.isawaitable(maybe_result):
        maybe_result = await maybe_result
    return maybe_result


def _final_validation_requests(task: dict[str, Any]) -> list[dict[str, Any]]:
    requests: list[dict[str, Any]] = []
    seen: set[tuple[str, ...]] = set()
    for expectation in task.get("test_expectations", []):
        command = _validation_command_from_expectation(expectation)
        if command is None:
            continue
        key = tuple(command)
        if key in seen:
            continue
        seen.add(key)
        requests.append(
            {
                "tool_name": "test_command",
                "arguments": {
                    "command": command,
                    "timeout_seconds": 120,
                },
                "working_directory": ".",
            }
        )
    return requests


def _validation_command_from_expectation(value: object) -> list[str] | None:
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        command = shlex.split(value)
    except ValueError:
        return None
    if not command:
        return None
    executable = Path(command[0]).name
    if executable == "pytest":
        return command
    if executable.startswith("python") and len(command) >= 3 and command[1:3] == ["-m", "pytest"]:
        return command
    return None


def _task_model_selection_text(task: dict[str, Any]) -> str:
    parts = [
        task.get("title"),
        task.get("goal"),
        task.get("description"),
        task.get("task"),
    ]
    for key in ("owned_paths", "acceptance_criteria", "test_expectations", "required_capabilities"):
        value = task.get(key)
        if isinstance(value, list):
            parts.extend(str(item) for item in value)
    return "\n".join(str(part) for part in parts if part)


def _synthetic_small_task_result(
    *,
    task: dict[str, Any],
    execution_metadata: dict[str, Any] | None,
    changed_files: list[str],
    tool_traces: list[ToolTrace],
    pending_tool_failures: list[str],
    allow_supervisor_validation_completion: bool = False,
) -> dict[str, Any] | None:
    if not allow_supervisor_validation_completion and not _can_synthesize_supervised_completion(
        task=task,
        execution_metadata=execution_metadata,
    ):
        return None
    if not changed_files:
        return None
    if not any(_is_successful_edit_trace(trace) for trace in tool_traces):
        return None
    passing_tests = [_trace_command(trace) for trace in tool_traces if _is_successful_test_trace(trace)]
    if not passing_tests:
        return None
    return {
        "tests_run": passing_tests,
        "test_status": "passed",
        "failures": [],
        "acceptance_criteria_coverage": [str(item) for item in task.get("acceptance_criteria", [])],
        "deliverables": [
            {
                "id": "D1",
                "type": "code_change",
                "description": "Implemented the scoped supervised task.",
                "required": True,
                "status": "satisfied",
                "evidence": [
                    *[
                        {"type": "changed_file", "ref": path, "status": "passed"}
                        for path in changed_files
                    ],
                    *[
                        {"type": "test_result", "ref": command, "status": "passed"}
                        for command in passing_tests
                    ],
                ],
            }
        ],
        "notes": "Supervisor synthesized completion after successful in-scope edit and passing test evidence.",
    }


def _can_synthesize_supervised_completion(
    *,
    task: dict[str, Any],
    execution_metadata: dict[str, Any] | None,
) -> bool:
    if _is_direct_small_task_execution(task=task, execution_metadata=execution_metadata):
        return True
    return False


def _synthetic_small_task_response(
    *,
    response: ModelResponse,
    task: dict[str, Any],
    execution_metadata: dict[str, Any] | None,
    changed_files: list[str],
    tool_traces: list[ToolTrace],
    pending_tool_failures: list[str],
    allow_supervisor_validation_completion: bool = False,
) -> ModelResponse | None:
    synthetic_result = _synthetic_small_task_result(
        task=task,
        execution_metadata=execution_metadata,
        changed_files=changed_files,
        tool_traces=tool_traces,
        pending_tool_failures=pending_tool_failures,
        allow_supervisor_validation_completion=allow_supervisor_validation_completion,
    )
    if synthetic_result is None:
        return None
    return ModelResponse(
        content=json.dumps({"worker_result": synthetic_result}, sort_keys=True),
        exit_code=0,
        stderr="",
        model=response.model,
        token_usage=response.token_usage,
    )
