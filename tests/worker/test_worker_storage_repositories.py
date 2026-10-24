import asyncio
import json

import pytest

from asec.application import A2aTaskService, AsecApplication, runtime_ports_from_context
from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.control.models import ProjectCreate, TaskCreate
from asec.runtime.app import AppContext
from asec.worker.models import WorkerRunCreate
from asec.monitoring.audit import list_events
from asec.worker.async_dispatch_jobs import (
    AsyncDispatchJobCreate,
    abandon_async_dispatch_job,
    complete_a2a_task_for_async_dispatch_job,
    count_async_dispatch_jobs,
    create_async_dispatch_job,
    get_async_dispatch_job,
    list_async_dispatch_jobs,
    mark_async_dispatch_job_completed,
    mark_async_dispatch_job_failed,
    mark_async_dispatch_job_started,
    recover_running_async_dispatch_job,
    retry_failed_async_dispatch_job,
    schedule_queued_async_dispatch_jobs,
)
from asec.monitoring.artifacts import now
from asec.tools.locks import acquire_lock, list_locks
from asec.worker.path_expansions import PathExpansionRequestCreate, create_path_expansion_request
from asec.worker.storage.repositories.path_expansions import get_path_expansion_request as get_path_expansion_request_row
from asec.worker.storage.repositories.worker_dispatcher import get_sprint_worker_run as get_sprint_worker_run_row
from asec.worker.storage.repositories.worker_dispatcher import insert_sprint_worker_run
from asec.worker.storage.repositories.worker_execution import get_worker_run_invocation_ids
from asec.worker.storage.repositories.worker_execution import update_worker_run_invocation_ids
from asec.worker.storage.repositories.worker_subloops import get_worker_subloop, list_worker_subloops
from asec.worker.storage.repositories.worker_teams import get_worker_team as get_worker_team_row
from asec.worker.storage.repositories.worker_teams import get_worker_team_task as get_worker_team_task_row
from asec.worker.storage.repositories.workers import get_worker_run as get_worker_run_row
from asec.worker.team_specs import WorkerTeamTaskSpec
from asec.worker.worker_subloops import create_worker_subloop
from asec.worker.worker_teams import create_worker_team, create_worker_team_tasks
from asec.worker.workers import create_worker_run
from tests.worker.test_workers import create_ready_task_with_context


def test_worker_subloop_repository_reads_created_subloop(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Subloop", "Desc", "."))
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], ["works"]),
    )
    subloop_id = create_worker_subloop(conn, config, task_id=task_id)

    assert get_worker_subloop(conn, subloop_id)["task_id"] == task_id
    assert [
        subloop["id"] for subloop in list_worker_subloops(conn, clauses=["project_id = ?"], params=[project_id])
    ] == [subloop_id]


def test_worker_repository_reads_created_run(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    worker_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))

    assert get_worker_run_row(conn, worker_run_id)["task_id"] == task_id


def test_worker_team_repository_reads_created_team_and_task(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    team_id = create_worker_team(conn, config, task_id=task_id)
    team_task_ids = create_worker_team_tasks(
        conn,
        config,
        worker_team_id=team_id,
        specs=[
            WorkerTeamTaskSpec(
                title="Slice",
                goal="Do one slice",
                owned_paths=["asec"],
                acceptance_criteria=["slice works"],
            )
        ],
    )

    assert get_worker_team_row(conn, team_id)["task_id"] == task_id
    assert get_worker_team_task_row(conn, team_task_ids[0])["worker_team_id"] == team_id


def test_dispatcher_repository_reads_created_sprint_worker_run(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Dispatch", "Desc", "."))
    sprint_worker_run_id = "dispatch-run-1"
    insert_sprint_worker_run(
        conn,
        sprint_worker_run_id=sprint_worker_run_id,
        project_id=project_id,
        sprint_plan_id=None,
        max_workers=1,
        started_by="test",
        started_at=now(),
        metadata_json="{}",
    )

    assert get_sprint_worker_run_row(conn, sprint_worker_run_id)["status"] == "running"


def test_async_dispatch_job_lifecycle_is_persisted(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Async Dispatch", "Desc", "."))
    job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(
            project_id=project_id,
            dispatch_options={"max_workers": 2, "enforce_tool_loop": True},
            requested_by="operator",
            metadata={"source": "test"},
        ),
    )

    created = get_async_dispatch_job(conn, job_id)
    assert created["status"] == "queued"
    assert created["dispatch_options"] == {"enforce_tool_loop": True, "max_workers": 2}
    assert created["metadata"] == {"source": "test"}
    assert [job["id"] for job in list_async_dispatch_jobs(conn, project_id=project_id, status="queued")] == [job_id]

    mark_async_dispatch_job_started(conn, config, job_id, metadata={"worker": "thread-1"})

    started = get_async_dispatch_job(conn, job_id)
    assert started["status"] == "running"
    assert started["started_at"] is not None
    assert started["metadata"] == {"worker": "thread-1"}
    insert_sprint_worker_run(
        conn,
        sprint_worker_run_id="dispatch-run-1",
        project_id=project_id,
        sprint_plan_id=None,
        max_workers=2,
        started_by="test",
        started_at=now(),
        metadata_json="{}",
    )

    mark_async_dispatch_job_completed(
        conn,
        config,
        job_id,
        sprint_worker_run_id="dispatch-run-1",
        metadata={"selected_task_count": 2},
    )

    completed = get_async_dispatch_job(conn, job_id)
    assert completed["status"] == "completed"
    assert completed["sprint_worker_run_id"] == "dispatch-run-1"
    assert completed["completed_at"] is not None
    assert completed["metadata"] == {"selected_task_count": 2}
    assert [
        event["event_type"] for event in list_events(conn) if event["target_id"] == job_id
    ] == [
        "async_dispatch_job.completed",
        "async_dispatch_job.started",
        "async_dispatch_job.queued",
    ]


def test_async_dispatch_job_claims_and_preserves_a2a_task_lease(conn, config):
    service = A2aTaskService(AsecApplication(runtime_ports_from_context(AppContext(config), conn, actor="a2a-test")))
    task = service.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Dispatch this asynchronously."}],
                "kind": "message",
            }
        }
    )

    job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(
            dispatch_options={"task_ids": ["worker-task-1"]},
            requested_by="operator",
            metadata={"source": "a2a-test"},
            a2a_task_id=str(task["id"]),
        ),
        actor="operator",
    )

    created = get_async_dispatch_job(conn, job_id)
    task_row = conn.execute("SELECT metadata FROM a2a_tasks WHERE id = ?", (str(task["id"]),)).fetchone()
    lease = json.loads(task_row["metadata"])["lease"]
    assert created["metadata"]["source"] == "a2a-test"
    assert created["metadata"]["a2a"] == {
        "task_id": task["id"],
        "lease_owner": f"async_dispatch_job:{job_id}",
        "lease_token": lease["token"],
        "lease_acquired_at": lease["acquiredAt"],
        "lease_expires_at": lease["expiresAt"],
    }

    mark_async_dispatch_job_started(conn, config, job_id, metadata={"worker": "thread-1"})
    started = get_async_dispatch_job(conn, job_id)
    assert started["metadata"]["worker"] == "thread-1"
    assert started["metadata"]["a2a"] == created["metadata"]["a2a"]

    mark_async_dispatch_job_failed(conn, config, job_id, error="RuntimeError: failed", metadata={"phase": "dispatch"})
    failed = get_async_dispatch_job(conn, job_id)
    assert failed["metadata"]["phase"] == "dispatch"
    assert failed["metadata"]["a2a"] == created["metadata"]["a2a"]


def test_async_dispatch_job_completes_a2a_task_with_owned_lease(conn, config):
    service = A2aTaskService(AsecApplication(runtime_ports_from_context(AppContext(config), conn, actor="a2a-test")))
    task = service.send_message(
        {
            "message": {
                "messageId": "message-1",
                "role": "user",
                "parts": [{"kind": "text", "text": "Dispatch this asynchronously."}],
                "kind": "message",
            }
        }
    )
    job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(a2a_task_id=str(task["id"])),
        actor="operator",
    )

    with pytest.raises(ValueError, match="active lease token"):
        service.complete_task(str(task["id"]))

    completed = complete_a2a_task_for_async_dispatch_job(
        conn,
        config,
        job_id,
        actor="operator",
        message_text="Worker job completed the A2A task.",
    )

    assert completed is not None
    assert completed["status"]["state"] == "completed"
    assert service.get_task(str(task["id"]))["status"]["state"] == "completed"
    assert [
        event["event_type"]
        for event in list_events(conn)
        if event["target_type"] == "async_dispatch_job" and event["target_id"] == job_id
    ] == [
        "async_dispatch_job.a2a_task_completed",
        "async_dispatch_job.queued",
    ]


def test_async_dispatch_job_failure_is_persisted(conn, config):
    job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate(requested_by="operator"))

    mark_async_dispatch_job_failed(conn, config, job_id, error="RuntimeError: failed", metadata={"phase": "dispatch"})

    failed = get_async_dispatch_job(conn, job_id)
    assert failed["status"] == "failed"
    assert failed["error"] == "RuntimeError: failed"
    assert failed["completed_at"] is not None
    assert failed["metadata"] == {"phase": "dispatch"}
    assert [event["event_type"] for event in list_events(conn) if event["target_id"] == job_id] == [
        "async_dispatch_job.failed",
        "async_dispatch_job.queued",
    ]


def test_async_dispatch_jobs_can_be_counted_by_project_and_status(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Async Dispatch Counts", "Desc", "."))
    other_project_id = create_project(conn, config, ProjectCreate("Other Async Dispatch Counts", "Desc", "."))
    running_job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate(project_id=project_id))
    failed_job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate(project_id=project_id))
    create_async_dispatch_job(conn, config, AsyncDispatchJobCreate(project_id=other_project_id))

    mark_async_dispatch_job_started(conn, config, running_job_id)
    mark_async_dispatch_job_failed(conn, config, failed_job_id, error="RuntimeError: failed")

    assert count_async_dispatch_jobs(conn, project_id=project_id) == 2
    assert count_async_dispatch_jobs(conn, project_id=project_id, status="running") == 1
    assert count_async_dispatch_jobs(conn, project_id=project_id, status="failed") == 1
    assert count_async_dispatch_jobs(conn, project_id=project_id, status="queued") == 0


def test_failed_async_dispatch_job_can_be_retried_as_new_queued_job(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Async Dispatch Retry", "Desc", "."))
    failed_job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(
            project_id=project_id,
            dispatch_options={"max_workers": 2, "task_ids": ["task-1"]},
            requested_by="operator",
        ),
    )
    mark_async_dispatch_job_failed(conn, config, failed_job_id, error="RuntimeError: failed")

    retry_job_id = retry_failed_async_dispatch_job(conn, config, failed_job_id, actor="operator")

    failed = get_async_dispatch_job(conn, failed_job_id)
    retry = get_async_dispatch_job(conn, retry_job_id)
    assert failed["status"] == "failed"
    assert retry["status"] == "queued"
    assert retry["project_id"] == project_id
    assert retry["dispatch_options"] == {"max_workers": 2, "task_ids": ["task-1"]}
    assert retry["metadata"] == {
        "retry_of": failed_job_id,
        "retry_reason": "RuntimeError: failed",
        "source": "async_dispatch_job.retry",
    }
    assert [
        event["event_type"] for event in list_events(conn) if event["target_id"] == retry_job_id
    ] == [
        "async_dispatch_job.retry_queued",
        "async_dispatch_job.queued",
    ]


def test_async_dispatch_job_retry_requires_failed_status(conn, config):
    job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate())

    try:
        retry_failed_async_dispatch_job(conn, config, job_id)
    except ValueError as exc:
        assert "requires failed status" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_queued_async_dispatch_job_can_be_abandoned(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Async Dispatch Abandon", "Desc", "."))
    job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate(project_id=project_id))

    abandon_async_dispatch_job(conn, config, job_id, reason="operator replaced the dispatch plan", actor="operator")

    abandoned = get_async_dispatch_job(conn, job_id)
    assert abandoned["status"] == "abandoned"
    assert abandoned["error"] == "abandoned: operator replaced the dispatch plan"
    assert abandoned["completed_at"] is not None
    assert abandoned["metadata"] == {
        "abandoned_from_status": "queued",
        "reason": "operator replaced the dispatch plan",
        "source": "async_dispatch_job.abandon",
    }
    assert [job["id"] for job in list_async_dispatch_jobs(conn, project_id=project_id, status="abandoned")] == [job_id]
    assert [event["event_type"] for event in list_events(conn) if event["target_id"] == job_id][:1] == [
        "async_dispatch_job.abandoned"
    ]


def test_running_async_dispatch_job_can_be_abandoned(conn, config):
    job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate())
    mark_async_dispatch_job_started(conn, config, job_id)

    abandon_async_dispatch_job(conn, config, job_id, reason="stale running job")

    abandoned = get_async_dispatch_job(conn, job_id)
    assert abandoned["status"] == "abandoned"
    assert abandoned["metadata"]["abandoned_from_status"] == "running"


def test_failed_async_dispatch_job_can_be_abandoned_for_cleanup(conn, config):
    job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate())
    mark_async_dispatch_job_failed(conn, config, job_id, error="RuntimeError: failed")

    abandon_async_dispatch_job(conn, config, job_id, reason="stale failed job")

    abandoned = get_async_dispatch_job(conn, job_id)
    assert abandoned["status"] == "abandoned"
    assert abandoned["metadata"]["abandoned_from_status"] == "failed"
    assert abandoned["metadata"]["original_error"] == "RuntimeError: failed"
    assert abandoned["metadata"]["reason"] == "stale failed job"


def test_running_async_dispatch_job_can_be_recovered_as_new_queued_job(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Async Dispatch Recover", "Desc", "."))
    running_job_id = create_async_dispatch_job(
        conn,
        config,
        AsyncDispatchJobCreate(
            project_id=project_id,
            dispatch_options={"max_workers": 2, "task_ids": ["task-1"]},
        ),
    )
    mark_async_dispatch_job_started(conn, config, running_job_id)
    owner = f"orchestrator:async-parallel-dispatch:{running_job_id}"
    assert acquire_lock(conn, "worker:path:pkg/module.py", owner, actor="orchestrator")

    recovery_job_id = recover_running_async_dispatch_job(
        conn,
        config,
        running_job_id,
        reason="worker process disappeared",
        actor="operator",
    )

    recovered_from = get_async_dispatch_job(conn, running_job_id)
    recovery = get_async_dispatch_job(conn, recovery_job_id)
    assert recovered_from["status"] == "abandoned"
    assert recovered_from["metadata"]["abandoned_from_status"] == "running"
    assert recovered_from["metadata"]["reason"] == "worker process disappeared"
    assert recovery["status"] == "queued"
    assert recovery["project_id"] == project_id
    assert recovery["dispatch_options"] == {"max_workers": 2, "task_ids": ["task-1"]}
    assert recovery["metadata"] == {
        "recovery_of": running_job_id,
        "recovery_reason": "worker process disappeared",
        "source": "async_dispatch_job.recover",
    }
    assert not [lock for lock in list_locks(conn) if lock["owner"] == owner]
    assert [
        event["event_type"] for event in list_events(conn) if event["target_id"] == recovery_job_id
    ] == [
        "async_dispatch_job.recovery_queued",
        "async_dispatch_job.queued",
    ]

    repeated_recovery_job_id = recover_running_async_dispatch_job(
        conn,
        config,
        running_job_id,
        reason="a repeated recovery request",
        actor="operator",
    )
    assert repeated_recovery_job_id == recovery_job_id
    assert len([job for job in list_async_dispatch_jobs(conn) if job["metadata"].get("recovery_of") == running_job_id]) == 1


def test_async_dispatch_job_recovery_requires_running_status(conn, config):
    job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate())

    try:
        recover_running_async_dispatch_job(conn, config, job_id, reason="not running")
    except ValueError as exc:
        assert "requires running status" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_queued_async_dispatch_jobs_can_be_scheduled_without_blocking(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Async Dispatch Schedule", "Desc", "."))
    first_job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate(project_id=project_id))
    second_job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate(project_id=project_id))
    started: list[tuple[str, str]] = []

    async def fake_runner(config, job_id, client_factory, team_lead_client_factory, actor):
        started.append((job_id, actor))

    async def run_schedule():
        result = await schedule_queued_async_dispatch_jobs(
            conn,
            config,
            project_id=project_id,
            client_factory=lambda: None,
            team_lead_client_factory=lambda: None,
            actor="scheduler",
            limit=1,
            job_runner=fake_runner,
        )
        await asyncio.sleep(0)
        return result

    result = asyncio.run(run_schedule())

    assert result.scheduled_job_ids == [first_job_id]
    assert result.skipped_job_ids == [second_job_id]
    assert result.to_dict() == {
        "scheduled_job_ids": [first_job_id],
        "skipped_job_ids": [second_job_id],
    }
    assert started == [(first_job_id, "scheduler")]


def test_async_dispatch_job_schedule_requires_positive_limit(conn, config):
    async def run_schedule():
        return await schedule_queued_async_dispatch_jobs(
            conn,
            config,
            client_factory=lambda: None,
            team_lead_client_factory=lambda: None,
            limit=0,
        )

    try:
        asyncio.run(run_schedule())
    except ValueError as exc:
        assert "limit must be at least 1" in str(exc)
    else:
        raise AssertionError("expected ValueError")


def test_background_async_dispatch_job_with_no_candidates_completes_without_raising(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Async Dispatch Background Failure", "Desc", "."))
    job_id = create_async_dispatch_job(conn, config, AsyncDispatchJobCreate(project_id=project_id))

    async def run_schedule():
        result = await schedule_queued_async_dispatch_jobs(
            conn,
            config,
            project_id=project_id,
            client_factory=lambda: None,
            team_lead_client_factory=lambda: None,
            limit=1,
        )
        await asyncio.gather(*result.tasks)
        return result

    result = asyncio.run(run_schedule())

    assert result.scheduled_job_ids == [job_id]
    completed = get_async_dispatch_job(conn, job_id)
    assert completed["status"] == "completed"
    assert completed["error"] is None


def test_path_expansion_repository_reads_created_request(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    worker_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    request_id = create_path_expansion_request(
        conn,
        config,
        PathExpansionRequestCreate(
            task_id=task_id,
            worker_run_id=worker_run_id,
            requested_paths=["pkg/extra.py"],
            reason="Needed because the deliverable requires importing a companion module.",
        ),
    )

    assert get_path_expansion_request_row(conn, request_id)["task_id"] == task_id


def test_worker_execution_repository_updates_invocation_ids(conn, config):
    _, task_id, _ = create_ready_task_with_context(conn, config)
    worker_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))

    update_worker_run_invocation_ids(conn, worker_run_id=worker_run_id, model_invocation_ids_json='["inv-1"]')

    assert get_worker_run_invocation_ids(conn, worker_run_id)["model_invocation_ids"] == '["inv-1"]'
