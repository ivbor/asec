import json
import asyncio
from pathlib import Path

import pytest

from asec.monitoring.artifacts import read_artifact
from asec.monitoring import logging_service
from asec.tools.models import ToolRequestCreate
from asec.monitoring.runtime_logs import RuntimeLogCreate, get_runtime_log, list_runtime_logs, record_runtime_log, summarize_arguments
from asec.tools.executor import create_tool_request, run_tool_request as run_tool_request_call


def run_tool_request(*args, **kwargs):
    return asyncio.run(run_tool_request_call(*args, **kwargs))


def test_runtime_log_records_compact_row_and_payload_artifact(conn, config):
    log_id = record_runtime_log(
        conn,
        config,
        RuntimeLogCreate(
            log_type="node_step",
            node_name="planner",
            action_type="task.ready",
            target_type="task",
            target_id="task-1",
            status="skipped",
            summary="operator gate",
            arguments_summary={"task_id": "task-1"},
            payload={"full": {"reason": "waiting for approval"}},
            metadata={"gate": "operator"},
        ),
        actor="orchestrator",
    )

    log = get_runtime_log(conn, log_id)

    assert log["log_type"] == "node_step"
    assert log["node_name"] == "planner"
    assert log["status"] == "skipped"
    assert log["arguments_summary"] == {"task_id": "task-1"}
    artifact = conn.execute("SELECT * FROM artifacts WHERE id = ?", (log["payload_ref"],)).fetchone()
    assert json.loads(read_artifact(config, artifact["content_ref"])) == {"full": {"reason": "waiting for approval"}}
    assert [row["id"] for row in list_runtime_logs(conn, log_type="node_step", status="skipped")] == [log_id]


def test_runtime_argument_summary_redacts_and_truncates_sensitive_values():
    summary = summarize_arguments(
        {
            "path": "asec/cli.py",
            "api_key": "secret-value",
            "content": "x" * 200,
            "nested": {"password": "hidden", "visible": "ok"},
        },
        max_string_length=12,
    )

    assert summary["path"] == "asec/cli.py"
    assert summary["api_key"] == "[redacted]"
    assert summary["content"] == "xxxxxxxxxxxx...[truncated]"
    assert summary["nested"] == {"password": "[redacted]", "visible": "ok"}


def test_tool_request_and_execution_runtime_logs_are_recorded(conn, config):
    request_id = create_tool_request(
        conn,
        config,
        ToolRequestCreate(
            requesting_agent="tester",
            tool_name="dry_run",
            arguments={"path": "asec/cli.py", "token": "secret-value"},
            working_directory=".",
        ),
        actor="worker",
    )

    result = run_tool_request(conn, config, request_id)

    assert result.exit_code == 0
    request_logs = list_runtime_logs(conn, log_type="tool_request")
    execution_logs = list_runtime_logs(conn, log_type="tool_execution")
    assert request_logs[0]["target_id"] == request_id
    assert request_logs[0]["arguments_summary"] == {"path": "asec/cli.py", "token": "[redacted]"}
    assert execution_logs[0]["target_id"] == request_id
    assert execution_logs[0]["status"] == "succeeded"
    assert execution_logs[0]["summary"] == "dry run validated"


def test_logging_service_is_monitoring_owned_and_consumes_redis_channel() -> None:
    source = Path(logging_service.__file__).read_text(encoding="utf-8")

    assert "ASEC_BROKER_URL" in source
    assert "ASEC_LOG_CHANNEL" in source
    assert "ASEC_LOG_FILE" in source
    assert "SUBSCRIBE" in source
    assert "print(line, flush=True)" in source


def test_logging_service_sink_writes_json_lines(tmp_path, capsys) -> None:
    path = tmp_path / "runtime.log"
    sink = logging_service.LogSink(path)

    sink.write({"event": "example", "value": 1})

    record = json.loads(path.read_text(encoding="utf-8"))
    assert record["event"] == "example"
    assert record["value"] == 1
    assert "timestamp" in record
    assert json.loads(capsys.readouterr().out)["event"] == "example"


def test_logging_service_redacts_password_from_broker_url() -> None:
    assert logging_service._redact_url("redis://user:secret@example.com:6379/0") == "redis://user:***@example.com:6379/0"
    assert logging_service._redact_url("redis://example.com:6379/0") == "redis://example.com:6379/0"


def test_logging_service_decodes_json_payloads() -> None:
    assert logging_service._decode_payload(b'{"ok": true}') == {"ok": True}
    assert logging_service._decode_payload(b"plain") == "plain"


def test_logging_service_resp_reader_parses_supported_values() -> None:
    stream = _BytesStream(b"+OK\r\n:3\r\n$5\r\nhello\r\n*2\r\n$7\r\nmessage\r\n$4\r\nbody\r\n")

    assert logging_service._read_resp(stream) == "OK"
    assert logging_service._read_resp(stream) == 3
    assert logging_service._read_resp(stream) == b"hello"
    assert logging_service._read_resp(stream) == [b"message", b"body"]


def test_logging_service_resp_reader_rejects_unsupported_prefix() -> None:
    with pytest.raises(ValueError, match="unsupported redis response prefix"):
        logging_service._read_resp(_BytesStream(b"?bad\r\n"))


def test_logging_service_send_redis_command_encodes_resp_array() -> None:
    sock = _FakeSocket()

    logging_service._send_redis_command(sock, "SUBSCRIBE", "asec.runtime.logs")

    assert sock.sent == b"*2\r\n$9\r\nSUBSCRIBE\r\n$17\r\nasec.runtime.logs\r\n"


class _BytesStream:
    def __init__(self, data: bytes) -> None:
        self.data = bytearray(data)

    def read(self, size: int) -> bytes:
        result = bytes(self.data[:size])
        del self.data[:size]
        return result

    def readline(self) -> bytes:
        index = self.data.index(10) + 1
        result = bytes(self.data[:index])
        del self.data[:index]
        return result


class _FakeSocket:
    def __init__(self) -> None:
        self.sent = b""

    def sendall(self, data: bytes) -> None:
        self.sent += data
