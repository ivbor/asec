import asyncio
import json
import multiprocessing
import sqlite3
import threading
import time

from asec.model_clients.base import ModelResponse
from asec.tools.locks import list_locks
from asec.control.tasks import get_task
from asec.tracing import list_trace_events
from asec.worker.async_dispatch_jobs import (
    AsyncDispatchJobCreate,
    create_async_dispatch_job,
    execute_async_dispatch_job,
)
from asec.worker.worker_dispatcher import dispatch_parallel_workers_async, get_sprint_worker_run
from asec.worker.workers import get_worker_run
from tests.worker.dispatcher_fakes import AsyncPromptToolRequestClient, PromptDecompositionClient
from tests.worker.dispatcher_helpers import copy_worker_prompt, create_ready_dispatch_task


def test_dispatch_parallel_workers_async_runs_supervised_tool_loop(conn, config):
    copy_worker_prompt(config)
    task_id = create_ready_dispatch_task(conn, config, "pkg", "Task one")
    worker = AsyncPromptToolRequestClient()

    result = asyncio.run(
        dispatch_parallel_workers_async(
            conn,
            config,
            client_factory=lambda: worker,
            team_lead_client_factory=lambda: PromptDecompositionClient(),
            task_ids=[task_id],
            max_workers=1,
            isolate_worktrees=False,
            enforce_tool_loop=True,
        )
    )

    assert result.selected_task_ids == [task_id]
    assert len(result.task_results) == 1
    task_result = result.task_results[0]
    assert task_result.worker_subloop_status == "succeeded"
    assert task_result.changed_files == ["pkg/module.py"]
    assert (config.root / "pkg" / "module.py").read_text(encoding="utf-8") == "VALUE = 'Task one'\n"
    assert get_sprint_worker_run(conn, result.sprint_worker_run_id)["metadata"]["execution_mode"] == "async"
    run = get_worker_run(conn, task_result.worker_run_id)
    assert len(run["tool_request_ids"]) == 1
    tool_events = [
        event
        for event in list_trace_events(conn, tool_execution_id=run["tool_request_ids"][0])
        if event["event_type"].startswith("tool.execution.")
    ]
    assert [event["metadata"]["execution_mode"] for event in tool_events] == ["async", "async"]
    assert get_task(conn, task_id)["status"] == "needs_review"


def test_dispatch_parallel_workers_async_runs_supervised_tools_for_non_overlapping_tasks(conn, config):
    copy_worker_prompt(config)
    task_one = create_ready_dispatch_task(conn, config, "pkg_one", "Task one")
    task_two = create_ready_dispatch_task(conn, config, "pkg_two", "Task two")

    result = asyncio.run(
        dispatch_parallel_workers_async(
            conn,
            config,
            client_factory=AsyncPromptToolRequestClient,
            team_lead_client_factory=PromptDecompositionClient,
            task_ids=[task_one, task_two],
            max_workers=2,
            isolate_worktrees=False,
            enforce_tool_loop=True,
        )
    )

    assert result.selected_task_ids == [task_one, task_two]
    assert result.skipped_tasks == []
    assert [task_result.worker_subloop_status for task_result in result.task_results] == ["succeeded", "succeeded"]
    assert [task_result.changed_files for task_result in result.task_results] == [
        ["pkg_one/module.py"],
        ["pkg_two/module.py"],
    ]
    assert (config.root / "pkg_one" / "module.py").read_text(encoding="utf-8") == "VALUE = 'Task one'\n"
    assert (config.root / "pkg_two" / "module.py").read_text(encoding="utf-8") == "VALUE = 'Task two'\n"
    assert list_locks(conn) == []
    for task_result in result.task_results:
        run = get_worker_run(conn, task_result.worker_run_id)
        assert len(run["tool_request_ids"]) == 1
        tool_events = [
            event
            for event in list_trace_events(conn, tool_execution_id=run["tool_request_ids"][0])
            if event["event_type"].startswith("tool.execution.")
        ]
        assert [event["metadata"]["execution_mode"] for event in tool_events] == ["async", "async"]
    assert get_task(conn, task_one)["status"] == "needs_review"
    assert get_task(conn, task_two)["status"] == "needs_review"


def test_async_dispatch_does_not_hold_sqlite_writer_lock_during_model_calls(conn, config):
    copy_worker_prompt(config)
    conn.execute("CREATE TABLE concurrency_probe (id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL)")
    conn.commit()
    task_id = create_ready_dispatch_task(
        conn,
        config,
        "billing",
        "Build billing platform",
        acceptance_criteria=[
            "subscription invoices are generated",
            "usage records are reconciled",
        ],
    )
    worker_client = ProbeWritingWorkerClient(config, "worker")
    team_lead_client = ProbeWritingTeamLeadClient(config, "team_lead")
    job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(
            dispatch_options={
                "task_ids": [task_id],
                "max_workers": 2,
                "isolate_worktrees": False,
                "enforce_tool_loop": True,
            }
        ),
    )

    result = asyncio.run(
        execute_async_dispatch_job(
            conn,
            config,
            job_id,
            client_factory=lambda: worker_client,
            team_lead_client_factory=lambda: team_lead_client,
        )
    )

    assert result.status == "completed"
    assert result.dispatch_result is not None
    assert {row["label"] for row in conn.execute("SELECT label FROM concurrency_probe").fetchall()} == {
        "team_lead",
        "worker",
    }


def test_async_dispatch_recovers_when_runtime_ledger_contends_with_real_sqlite_writer(conn, config):
    """Exercise the ledger's separate connection against an actual temporary writer lock."""
    copy_worker_prompt(config)
    conn.execute("CREATE TABLE concurrency_probe (id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL)")
    conn.commit()
    task_id = create_ready_dispatch_task(conn, config, "billing", "Build billing platform")
    holder = RuntimeLedgerContentionLead(config)

    started = time.monotonic()
    result = asyncio.run(
        dispatch_parallel_workers_async(
            conn,
            config,
            client_factory=AsyncPromptToolRequestClient,
            team_lead_client_factory=lambda: holder,
            task_ids=[task_id],
            max_workers=1,
            isolate_worktrees=False,
            enforce_tool_loop=True,
        )
    )
    holder.join()

    # This includes supervised worker-tool execution; the assertion is a
    # deadlock guard, not a microbenchmark for the normal dispatch path.
    assert time.monotonic() - started < 15
    assert result.task_results[0].error is None
    assert result.task_results[0].worker_subloop_status == "succeeded"
    assert [row["label"] for row in conn.execute("SELECT label FROM concurrency_probe").fetchall()] == ["ledger-contention"]


def test_async_dispatch_recovers_from_cross_process_runtime_ledger_contention(conn, config):
    """The ledger must tolerate a real OS-process SQLite writer, not only a thread."""
    copy_worker_prompt(config)
    conn.execute("CREATE TABLE concurrency_probe (id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL)")
    conn.commit()
    task_id = create_ready_dispatch_task(conn, config, "catalog", "Build catalog platform")
    holder = CrossProcessRuntimeLedgerContentionLead(config)

    result = asyncio.run(
        dispatch_parallel_workers_async(
            conn,
            config,
            client_factory=AsyncPromptToolRequestClient,
            team_lead_client_factory=lambda: holder,
            task_ids=[task_id],
            max_workers=1,
            isolate_worktrees=False,
            enforce_tool_loop=True,
        )
    )
    holder.join()

    assert result.task_results[0].error is None
    assert result.task_results[0].worker_subloop_status == "succeeded"
    assert [row["label"] for row in conn.execute("SELECT label FROM concurrency_probe").fetchall()] == [
        "cross-process-ledger-contention"
    ]


def test_dispatch_recovers_after_writer_process_is_terminated(conn, config):
    """SQLite/WAL must recover after a writer disappears without committing."""
    copy_worker_prompt(config)
    conn.execute("CREATE TABLE concurrency_probe (id INTEGER PRIMARY KEY AUTOINCREMENT, label TEXT NOT NULL)")
    conn.commit()
    context = multiprocessing.get_context("spawn")
    acquired = context.Event()
    holder = context.Process(target=_hold_sqlite_writer_process, args=(str(config.db_path), acquired, "crash-holder", 60.0))
    holder.start()
    assert acquired.wait(timeout=5), "writer process did not acquire SQLite lock"
    holder.terminate()
    holder.join(timeout=5)
    assert holder.exitcode is not None

    task_id = create_ready_dispatch_task(conn, config, "recovery", "Recover after writer interruption")
    result = asyncio.run(
        dispatch_parallel_workers_async(
            conn,
            config,
            client_factory=AsyncPromptToolRequestClient,
            team_lead_client_factory=PromptDecompositionClient,
            task_ids=[task_id],
            max_workers=1,
            isolate_worktrees=False,
            enforce_tool_loop=True,
        )
    )

    assert result.task_results[0].error is None
    assert result.task_results[0].worker_subloop_status == "succeeded"
    assert conn.execute("PRAGMA integrity_check").fetchone()[0] == "ok"
    assert conn.execute("SELECT label FROM concurrency_probe").fetchall() == []


class ProbeWritingTeamLeadClient(PromptDecompositionClient):
    def __init__(self, config, label: str) -> None:
        super().__init__()
        self.config = config
        self.label = label

    async def complete(self, request):
        _probe_sqlite_writer(self.config, self.label)
        payload = json.loads(request.prompt)
        if "internal_tasks" in payload.get("output_contract", {}):
            parent = payload["parent_task"]
            criterion = (parent["acceptance_criteria"] or [parent["goal"]])[0]
            return ModelResponse(
                content=json.dumps(
                    {
                        "internal_tasks": [
                            {
                                "title": parent["title"],
                                "goal": f"Implement this worker-team package: {criterion}",
                                "owned_paths": parent["owned_paths"],
                                "acceptance_criteria": [criterion],
                                "test_expectations": parent["test_expectations"],
                                "focused_validation": [f"focused evidence for {criterion}"],
                                "parent_acceptance_owned": [criterion],
                                "assigned_role": parent["owner_role"],
                                "estimated_reads": 1,
                                "estimated_writes": 1,
                                "split_reason": "Single package slice for concurrency probe.",
                            }
                        ],
                        "rationale": "Single package slice for concurrency probe.",
                    }
                ),
                exit_code=0,
                model="fake-team-lead",
            )
        return await super().complete(request)


class ProbeWritingWorkerClient(AsyncPromptToolRequestClient):
    def __init__(self, config, label: str) -> None:
        super().__init__()
        self.config = config
        self.label = label

    async def complete(self, request):
        _probe_sqlite_writer(self.config, self.label)
        return await super().complete(request)


def _probe_sqlite_writer(config, label: str) -> None:
    probe = sqlite3.connect(config.db_path, timeout=0.05)
    try:
        probe.execute("PRAGMA busy_timeout = 50")
        probe.execute("INSERT INTO concurrency_probe(label) VALUES (?)", (label,))
        probe.commit()
    finally:
        probe.close()


class RuntimeLedgerContentionLead(PromptDecompositionClient):
    """Hold a real writer lock exactly while team-lead completion is logged."""

    def __init__(self, config) -> None:
        super().__init__()
        self.config = config
        self.acquired = threading.Event()
        self.thread: threading.Thread | None = None

    async def complete(self, request):
        self.thread = threading.Thread(target=self._hold_writer, daemon=True)
        self.thread.start()
        assert self.acquired.wait(timeout=1), "contention writer did not acquire SQLite lock"
        return await super().complete(request)

    def join(self) -> None:
        assert self.thread is not None
        self.thread.join(timeout=2)
        assert not self.thread.is_alive(), "contention writer did not release SQLite lock"

    def _hold_writer(self) -> None:
        holder = sqlite3.connect(self.config.db_path, timeout=0.5)
        try:
            holder.execute("PRAGMA busy_timeout = 500")
            holder.execute("BEGIN IMMEDIATE")
            holder.execute("INSERT INTO concurrency_probe(label) VALUES ('ledger-contention')")
            self.acquired.set()
            time.sleep(0.2)
            holder.commit()
        finally:
            holder.close()


class CrossProcessRuntimeLedgerContentionLead(PromptDecompositionClient):
    def __init__(self, config) -> None:
        super().__init__()
        self.config = config
        self.context = multiprocessing.get_context("spawn")
        self.acquired = self.context.Event()
        self.process: multiprocessing.Process | None = None

    async def complete(self, request):
        self.process = self.context.Process(
            target=_hold_sqlite_writer_process,
            args=(str(self.config.db_path), self.acquired, "cross-process-ledger-contention", 0.25),
        )
        self.process.start()
        assert self.acquired.wait(timeout=5), "cross-process writer did not acquire SQLite lock"
        return await super().complete(request)

    def join(self) -> None:
        assert self.process is not None
        self.process.join(timeout=5)
        assert not self.process.is_alive(), "cross-process writer did not release SQLite lock"
        assert self.process.exitcode == 0


def _hold_sqlite_writer_process(db_path: str, acquired, label: str, hold_seconds: float) -> None:
    holder = sqlite3.connect(db_path, timeout=1)
    try:
        holder.execute("PRAGMA busy_timeout = 1000")
        holder.execute("BEGIN IMMEDIATE")
        holder.execute("INSERT INTO concurrency_probe(label) VALUES (?)", (label,))
        acquired.set()
        time.sleep(hold_seconds)
        holder.commit()
    finally:
        holder.close()
