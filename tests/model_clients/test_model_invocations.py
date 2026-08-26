import json

import pytest

from asec.monitoring.artifacts import read_artifact
from asec.model_clients.invocations import (
    backfill_model_invocation_token_usage,
    create_model_invocation_result,
    get_model_invocation_result,
    list_model_invocation_results,
)
from asec.model_clients.models import ModelInvocationResultCreate
from asec.tracing import TraceContext, list_trace_events


def test_model_invocation_result_model_validates_required_fields():
    ModelInvocationResultCreate(
        role="sprint_planner",
        exit_code=0,
        error_class="none",
        retryable=False,
        resolution_strategy="continue",
    ).validate()

    with pytest.raises(ValueError, match="role"):
        ModelInvocationResultCreate(
            role="",
            exit_code=0,
            error_class="none",
            retryable=False,
            resolution_strategy="continue",
        ).validate()

    with pytest.raises(ValueError, match="exit_code"):
        ModelInvocationResultCreate(
            role="pm",
            exit_code=-1,
            error_class="transport_error",
            retryable=True,
            resolution_strategy="retry_same_task",
        ).validate()


def test_create_model_invocation_result_writes_metadata_and_artifacts(conn, config):
    invocation_id = create_model_invocation_result(
        conn,
        config,
        ModelInvocationResultCreate(
            role="sprint_planner",
            prompt_definition_id=None,
            model="static",
            exit_code=1,
            error_class="schema_invalid",
            retryable=False,
            resolution_strategy="reformulate_task",
            prompt={"system": "sprint prompt", "input": {"project_id": "project-1"}},
            output={"sprint_plan": {"goal": ""}},
            stderr="",
            token_usage={"prompt_tokens": 10, "completion_tokens": 20},
            metadata={"fixture_id": "approved_architecture_to_platform_sprint"},
        ),
        actor="model_call_test_runner",
    )

    row = get_model_invocation_result(conn, invocation_id)
    assert row is not None
    assert row["role"] == "sprint_planner"
    assert row["model"] == "static"
    assert row["error_class"] == "schema_invalid"
    assert row["retryable"] == 0
    assert row["resolution_strategy"] == "reformulate_task"
    assert json.loads(row["token_usage"]) == {"completion_tokens": 20, "prompt_tokens": 10}
    assert json.loads(row["metadata"]) == {
        "fixture_id": "approved_architecture_to_platform_sprint",
        "token_usage_source": "provider",
    }


    assert row["prompt_ref"]
    assert row["output_ref"]
    assert row["stderr_ref"]

    prompt_artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (row["prompt_ref"],)).fetchone()
    output_artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (row["output_ref"],)).fetchone()
    stderr_artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (row["stderr_ref"],)).fetchone()
    assert prompt_artifact["artifact_type"] == "model_invocation"
    assert json.loads(read_artifact(config, prompt_artifact["content_ref"]))["system"] == "sprint prompt"
    assert json.loads(read_artifact(config, output_artifact["content_ref"]))["sprint_plan"]["goal"] == ""
    assert read_artifact(config, stderr_artifact["content_ref"]) == ""

    audit = conn.execute(
        "SELECT * FROM audit_events WHERE target_type = ? AND target_id = ?",
        ("model_invocation_result", invocation_id),
    ).fetchone()
    assert audit is not None
    assert audit["event_type"] == "model_invocation.recorded"
    trace_events = list_trace_events(conn, model_invocation_id=invocation_id)
    assert len(trace_events) == 1
    assert trace_events[0]["event_type"] == "model.invocation.failed"
    assert trace_events[0]["source"] == "model.sprint_planner"
    assert trace_events[0]["metadata"]["error_class"] == "schema_invalid"


def test_list_model_invocation_results_filters_by_role_and_error_class(conn, config):
    first_id = create_model_invocation_result(
        conn,
        config,
        ModelInvocationResultCreate(
            role="pm",
            exit_code=0,
            error_class="none",
            retryable=False,
            resolution_strategy="continue",
            output={"ok": True},
        ),
    )
    second_id = create_model_invocation_result(
        conn,
        config,
        ModelInvocationResultCreate(
            role="sprint_planner",
            exit_code=1,
            error_class="rate_limited",
            retryable=True,
            resolution_strategy="retry_same_task",
            stderr="rate limit exceeded",
        ),
    )

    assert [row["id"] for row in list_model_invocation_results(conn, role="pm")] == [first_id]
    assert [row["id"] for row in list_model_invocation_results(conn, error_class="rate_limited")] == [second_id]


def test_create_model_invocation_result_records_finished_trace_with_supplied_context(conn, config):
    context = TraceContext.new_graph_run(project_id="project-1", task_id="task-1").enter_subgraph().enter_node()
    invocation_id = create_model_invocation_result(
        conn,
        config,
        ModelInvocationResultCreate(
            role="worker",
            model="fake-model",
            exit_code=0,
            error_class="none",
            retryable=False,
            resolution_strategy="continue",
            output={"ok": True},
        ),
        trace_context=context,
    )

    trace_events = list_trace_events(conn, graph_run_id=context.graph_run_id)
    assert [event["event_type"] for event in trace_events] == ["model.invocation.finished"]
    assert trace_events[0]["node_run_id"] == context.node_run_id
    assert trace_events[0]["model_invocation_id"] == invocation_id
    assert trace_events[0]["project_id"] == "project-1"
    assert trace_events[0]["task_id"] == "task-1"
    assert trace_events[0]["metadata"]["model"] == "fake-model"


def test_backfill_model_invocation_token_usage_reads_persisted_artifacts(conn, config):
    invocation_id = create_model_invocation_result(
        conn,
        config,
        ModelInvocationResultCreate(
            role="project_manager",
            exit_code=0,
            error_class="none",
            retryable=False,
            resolution_strategy="continue",
            prompt={"system": "system", "input": "request"},
            output={"answer": "done"},
            metadata={"fixture_id": "backfill"},
        ),
    )
    conn.execute("UPDATE model_invocation_results SET token_usage = NULL WHERE id = ?", (invocation_id,))
    conn.commit()

    assert backfill_model_invocation_token_usage(conn, config) == {
        "scanned": 1,
        "backfilled": 1,
        "skipped_missing_artifacts": 0,
    }
    row = get_model_invocation_result(conn, invocation_id)
    assert json.loads(row["metadata"])["token_usage_source"] == "estimated_backfill"
    assert json.loads(row["token_usage"])["total_tokens"] > 0


def test_create_model_invocation_result_records_timeout_trace(conn, config):
    invocation_id = create_model_invocation_result(
        conn,
        config,
        ModelInvocationResultCreate(
            role="worker",
            exit_code=1,
            error_class="timeout",
            retryable=True,
            resolution_strategy="retry_same_task",
            stderr="timed out",
        ),
    )

    trace_events = list_trace_events(conn, model_invocation_id=invocation_id)
    assert [event["event_type"] for event in trace_events] == ["model.invocation.timed_out"]
    assert trace_events[0]["status"] == "timed_out"


def test_create_model_invocation_result_rejects_unknown_error_class(conn, config):
    with pytest.raises(ValueError, match="error_class"):
        create_model_invocation_result(
            conn,
            config,
            ModelInvocationResultCreate(
                role="pm",
                exit_code=1,
                error_class="made_up",
                retryable=False,
                resolution_strategy="ask_human",
            ),
        )


def test_create_model_invocation_result_rejects_unknown_resolution_strategy(conn, config):
    with pytest.raises(ValueError, match="resolution_strategy"):
        create_model_invocation_result(
            conn,
            config,
            ModelInvocationResultCreate(
                role="pm",
                exit_code=1,
                error_class="unknown_model_error",
                retryable=False,
                resolution_strategy="wait_for_magic",
            ),
        )


def test_model_invocation_results_table_exists_after_init(conn):
    columns = {row["name"] for row in conn.execute("PRAGMA table_info(model_invocation_results)").fetchall()}
    assert {
        "id",
        "role",
        "model",
        "exit_code",
        "error_class",
        "retryable",
        "resolution_strategy",
        "prompt_ref",
        "output_ref",
        "stderr_ref",
        "token_usage",
        "metadata",
    } <= columns
