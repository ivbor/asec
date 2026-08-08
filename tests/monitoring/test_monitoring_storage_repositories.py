import json

from asec.model_clients.invocations import create_model_invocation_result
from asec.control.models import ProjectCreate
from asec.model_clients.models import ModelInvocationResultCreate
from asec.monitoring.artifacts import write_artifact
from asec.monitoring.runtime_logs import RuntimeLogCreate, record_runtime_log
from asec.monitoring.storage.repositories.artifacts import get_artifact as get_artifact_row
from asec.monitoring.storage.repositories.monitoring import get_model_invocation_result as get_model_invocation_result_row
from asec.monitoring.storage.repositories.monitoring import get_runtime_log as get_runtime_log_row
from asec.monitoring.storage.repositories.monitoring import get_trace_event as get_trace_event_row
from asec.control.projects import create_project
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event


def test_monitoring_repository_reads_created_records(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Monitoring", "Desc", "."))
    runtime_log_id = record_runtime_log(
        conn,
        config,
        RuntimeLogCreate(
            log_type="node",
            action_type="node.started",
            status="started",
            summary="node started",
            project_id=project_id,
        ),
    )
    invocation_id = create_model_invocation_result(
        conn,
        config,
        ModelInvocationResultCreate(
            role="worker",
            prompt="prompt",
            output="output",
            project_id=project_id,
            exit_code=0,
            error_class="none",
            retryable=False,
            resolution_strategy="continue",
        ),
    )
    trace_id = record_trace_event(
        conn,
        TraceEventCreate(
            event_type="node.started",
            actor="test",
            source="test",
            summary="trace",
            context=TraceContext(project_id=project_id),
            status="started",
        ),
    )

    assert get_runtime_log_row(conn, runtime_log_id)["project_id"] == project_id
    assert get_model_invocation_result_row(conn, invocation_id)["role"] == "worker"
    assert get_trace_event_row(conn, trace_id)["event_type"] == "node.started"


def test_artifact_repository_reads_created_record(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Artifacts", "Desc", "."))
    artifact_id = write_artifact(
        conn,
        config,
        "summary",
        {"status": "ok"},
        created_by="test",
        project_id=project_id,
    )

    row = get_artifact_row(conn, artifact_id)

    assert row["artifact_type"] == "summary"
    assert row["project_id"] == project_id
    assert json.loads((config.root / row["content_ref"]).read_text(encoding="utf-8")) == {"status": "ok"}
