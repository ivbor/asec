import json

from asec.cli import build_parser
from asec.interfaces.cli.inspection import cmd_trace_list, cmd_trace_show
from asec.tracing import TraceContext, TraceEventCreate, record_trace_event


def test_approval_and_lock_cli_are_registered():
    parser = build_parser()
    approval_args = parser.parse_args( ["debug", "approval", "list", "--project-id", "project-1"])
    lock_args = parser.parse_args( ["debug", "lock", "list"])
    assert approval_args.func.__name__ == "cmd_approval_list"
    assert approval_args.project_id == "project-1"
    assert lock_args.func.__name__ == "cmd_lock_list"


def test_runtime_log_cli_is_registered():
    parser = build_parser()
    list_args = parser.parse_args(
        [
            "debug",
            "runtime-log",
            "list",
            "--project-id",
            "project-1",
            "--task-id",
            "task-1",
            "--run-id",
            "run-1",
            "--log-type",
            "tool_execution",
            "--action-type",
            "tool.execute",
            "--status",
            "succeeded",
        ]
    )
    show_args = parser.parse_args( ["debug", "runtime-log", "show", "log-1"])

    assert list_args.func.__name__ == "cmd_runtime_log_list"
    assert list_args.project_id == "project-1"
    assert list_args.task_id == "task-1"
    assert list_args.run_id == "run-1"
    assert list_args.log_type == "tool_execution"
    assert list_args.action_type == "tool.execute"
    assert list_args.status == "succeeded"
    assert show_args.func.__name__ == "cmd_runtime_log_show"
    assert show_args.log_id == "log-1"


def test_trace_cli_is_registered():
    parser = build_parser()
    list_args = parser.parse_args(
        [
            "debug",
            "trace",
            "list",
            "--graph-run-id",
            "graph-1",
            "--subgraph-run-id",
            "subgraph-1",
            "--node-run-id",
            "node-1",
            "--event-type",
            "node.started",
            "--project-id",
            "project-1",
            "--task-id",
            "task-1",
            "--worker-run-id",
            "worker-1",
            "--model-invocation-id",
            "model-1",
            "--tool-execution-id",
            "tool-1",
            "--lock-id",
            "lock-1",
            "--limit",
            "10",
        ]
    )
    show_args = parser.parse_args( ["debug", "trace", "show", "event-1"])

    assert list_args.func.__name__ == "cmd_trace_list"
    assert list_args.graph_run_id == "graph-1"
    assert list_args.subgraph_run_id == "subgraph-1"
    assert list_args.node_run_id == "node-1"
    assert list_args.event_type == "node.started"
    assert list_args.project_id == "project-1"
    assert list_args.task_id == "task-1"
    assert list_args.worker_run_id == "worker-1"
    assert list_args.model_invocation_id == "model-1"
    assert list_args.tool_execution_id == "tool-1"
    assert list_args.lock_id == "lock-1"
    assert list_args.limit == 10
    assert show_args.func.__name__ == "cmd_trace_show"
    assert show_args.event_id == "event-1"


def test_trace_cli_lists_and_shows_events(conn, config, capsys):
    event_id = record_trace_event(
        conn,
        TraceEventCreate(
            event_type="node.started",
            actor="tester",
            source="test.node",
            summary="node started",
            context=TraceContext.new_graph_run(project_id="project-1", task_id="task-1").enter_node(),
            target_type="node",
            target_id="node-1",
            status="started",
            metadata={"kind": "test"},
        ),
    )
    conn.commit()
    parser = build_parser()

    list_args = parser.parse_args(
        [
            "--root",
            str(config.root),
            "debug",
                "trace",
            "list",
            "--project-id",
            "project-1",
            "--event-type",
            "node.started",
        ]
    )
    cmd_trace_list(list_args)
    listed = json.loads(capsys.readouterr().out)
    assert [event["id"] for event in listed] == [event_id]
    assert listed[0]["metadata"] == {"kind": "test"}

    show_args = parser.parse_args(["--root", str(config.root), "debug", "trace", "show", event_id])
    cmd_trace_show(show_args)
    shown = json.loads(capsys.readouterr().out)
    assert shown["id"] == event_id
    assert shown["source"] == "test.node"
