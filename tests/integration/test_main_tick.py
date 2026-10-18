import asyncio
import json
from pathlib import Path

from asec.planning.architecture_versions import create_architecture_package_revision
from asec.control.capability_reports import create_capability_check_report
from asec.monitoring.audit import list_events
from asec.review.code_audits import list_code_audit_triggers
from tests.review.test_code_audits import _accepted_worker_run, _project_with_scanned_map
from asec.code_intelligence import assemble_task_context, list_codebase_maps, scan_codebase_map
from asec.control.models import CapabilityCheckReportCreate, ProjectCreate, TaskCreate
from asec.planning.models import ArchitecturePackageRevisionCreate, SprintTaskCandidateCreate
from asec.worker.models import WorkerResultCreate, WorkerRunCreate
from asec.model_clients.base import ModelRequest, ModelResponse
from asec.graph.main import get_main_tick_status, run_main_tick_async
from asec.control.projects import create_project
from asec.review.quality_benchmarks import regression_coverage_command_text
from asec.monitoring.runtime_logs import list_runtime_logs
from asec.planning.sprint_plans import approve_sprint_plan, create_sprint_plan
from asec.planning.sprint_tasks import list_sprint_task_candidates
from asec.planning.sprint_tasks import create_sprint_task_candidate, promote_sprint_task_candidates
from asec.control.states import transition_task
from asec.control.tasks import create_task, get_task
from asec.tracing import list_trace_events
from asec.worker.workers import (
    create_worker_run,
    submit_worker_result,
)
from tests.planning.test_architecture_versions import make_approved_package
from tests.planning.test_sprint_plans import sprint_plan_create


def run_main_tick(*args, **kwargs):
    return asyncio.run(run_main_tick_async(*args, **kwargs))


class IterativeToolClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        if len(self.requests) == 1:
            return ModelResponse(
                content=json.dumps(
                    {
                        "tool_execution_requests": [
                            {
                                "tool_name": "write_file",
                                "arguments": {"path": "pkg/module.py", "content": "def run():\n    return 'server'\n"},
                                "working_directory": ".",
                            }
                        ],
                        "worker_result": {
                            "tests_run": [regression_coverage_command_text()],
                            "test_status": "passed",
                            "failures": [],
                            "acceptance_criteria_coverage": ["module is updated"],
                            "notes": "requested write",
                        },
                    }
                ),
                exit_code=0,
                model="fake-worker",
            )
        return ModelResponse(
            content=json.dumps(
                {
                    "tool_execution_requests": [],
                    "worker_result": {
                        "tests_run": [regression_coverage_command_text()],
                        "test_status": "passed",
                        "failures": [],
                        "acceptance_criteria_coverage": ["module is updated"],
                        "notes": "done",
                    },
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class PromptAwareWorkerClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        return ModelResponse(
            content=json.dumps(
                {
                    "tool_execution_requests": [],
                    "worker_result": {
                        "tests_run": [regression_coverage_command_text()],
                        "test_status": "passed",
                        "failures": [],
                        "acceptance_criteria_coverage": payload["task"]["acceptance_criteria"],
                        "notes": "done",
                    },
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class UnclearRequirementsBlockerClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(
            content=json.dumps(
                {
                    "tool_execution_requests": [],
                    "worker_result": {
                        "tests_run": [],
                        "test_status": "blocked",
                        "failures": [],
                        "acceptance_criteria_coverage": [],
                        "notes": "Blocked because product requirements are ambiguous.",
                        "blocker_report": {
                            "blocker_type": "unclear_requirements",
                            "blocked_on": "Whether spreadsheet formulas must be preserved or only computed values are required.",
                            "evidence": [
                                "task asks for parser behavior but acceptance criteria do not define formula handling"
                            ],
                            "why_worker_cannot_continue": (
                                "The implementation and regression tests differ depending on the product decision."
                            ),
                            "recommended_repair": "Ask PM/client to clarify formula preservation requirements.",
                        },
                    },
                }
            ),
            exit_code=0,
            model="fake-worker",
        )


class TeamLeadDecompositionClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        return ModelResponse(
            content=json.dumps(
                {
                    "internal_tasks": [
                        {
                            "title": "First orchestrated slice",
                            "goal": "Implement only the first orchestrated slice.",
                            "owned_paths": ["pkg"],
                            "acceptance_criteria": ["first slice is done"],
                            "test_expectations": [regression_coverage_command_text()],
                            "focused_validation": [regression_coverage_command_text()],
                            "parent_acceptance_owned": ["first slice is done"],
                            "assigned_role": "platform",
                            "estimated_reads": 1,
                            "estimated_writes": 1,
                            "split_reason": "Small executable slice for the first parent criterion.",
                        },
                        {
                            "title": "Second orchestrated slice",
                            "goal": "Implement only the second orchestrated slice.",
                            "owned_paths": ["pkg"],
                            "acceptance_criteria": ["second slice is done"],
                            "test_expectations": [regression_coverage_command_text()],
                            "focused_validation": [regression_coverage_command_text()],
                            "parent_acceptance_owned": ["second slice is done"],
                            "assigned_role": "platform",
                            "estimated_reads": 1,
                            "estimated_writes": 1,
                            "split_reason": "Small executable slice for the second parent criterion.",
                        },
                    ]
                }
            ),
            exit_code=0,
            model="fake-team-lead",
        )


class DecompositionForModuleUpdateClient:
    def __init__(self) -> None:
        self.requests: list[ModelRequest] = []

    async def complete(self, request: ModelRequest) -> ModelResponse:
        self.requests.append(request)
        payload = json.loads(request.prompt)
        parent = payload["parent_task"]
        return ModelResponse(
            content=json.dumps(
                {
                    "internal_tasks": [
                        {
                            "title": parent["title"],
                            "goal": parent["goal"],
                            "owned_paths": parent["owned_paths"],
                            "acceptance_criteria": parent["acceptance_criteria"],
                            "test_expectations": parent["test_expectations"],
                            "assigned_role": parent["owner_role"],
                        }
                    ]
                }
            ),
            exit_code=0,
            model="fake-team-lead",
        )


def test_main_tick_scans_context_and_moves_planned_task_to_ready(conn, config):
    project_id, task_id = _planned_task(conn, config)

    result = run_main_tick(conn, config, project_id=project_id)

    assert [action.action_type for action in result.actions] == [
        "code_map.scan",
        "task_context.assemble",
        "task.ready",
    ]
    task = get_task(conn, task_id)
    assert task["status"] == "ready"
    assert task["context_bundle_id"] is not None
    status = get_main_tick_status(conn, project_id=project_id)
    assert status.ready_tasks == 1
    assert status.planned_tasks == 0
    assert status.queued_async_dispatch_jobs == 0
    assert status.running_async_dispatch_jobs == 0
    assert status.failed_async_dispatch_jobs == 0
    logs = list_runtime_logs(conn, project_id=project_id)
    assert [log["action_type"] for log in logs] == [
        "code_map.scan",
        "task_context.assemble",
        "task.ready",
        "main_tick.completed",
    ]
    assert "main_tick.completed" in [event["event_type"] for event in list_events(conn)]
    trace_events = list_trace_events(conn, project_id=project_id)
    assert "graph.run.started" in [event["event_type"] for event in trace_events]
    assert [event["source"] for event in trace_events if event["event_type"] == "node.started"] == [
        "main_tick.pm_interview",
        "main_tick.planning_subgraphs",
        "main_tick.scan_code_maps",
        "main_tick.assemble_task_contexts",
        "main_tick.promote_ready_tasks",
        "main_tick.review_worker_results",
        "main_tick.finalize_subloops",
        "main_tick.escalate_subloops",
        "main_tick.gate_code_audits",
    ]


def test_main_tick_stops_at_missing_capability_gate(conn, config):
    project_id, task_id = _planned_task(conn, config, required_capabilities=["missing_tool"])

    result = run_main_tick(conn, config, project_id=project_id)

    actions = {action.action_type: action for action in result.actions}
    assert actions["task_context.assemble"].status == "done"
    assert actions["task.ready"].status == "skipped"
    assert "missing_tool" in actions["task.ready"].summary
    task = get_task(conn, task_id)
    assert task["status"] == "planned"
    assert task["context_bundle_id"] is not None


def test_main_tick_gates_pending_code_audit_trigger_with_next_action(conn, config):
    project_id = _project_with_scanned_map(conn, config)
    _accepted_worker_run(conn, config, project_id, "pkg/first.py")
    _accepted_worker_run(conn, config, project_id, "pkg/second.py")
    _accepted_worker_run(conn, config, project_id, "pkg/third.py")
    trigger = list_code_audit_triggers(conn, project_id=project_id, status="pending")[0]

    result = run_main_tick(conn, config, project_id=project_id)

    actions = [action for action in result.actions if action.action_type == "code_audit.report.gate"]
    assert len(actions) == 1
    assert actions[0].target_type == "code_audit_trigger"
    assert actions[0].target_id == trigger["id"]
    assert actions[0].status == "blocked"
    assert actions[0].metadata["project_id"] == project_id
    assert actions[0].metadata["report_creation_mode"] == "operator_gated"
    assert "create a code-audit report" in actions[0].metadata["next_action"]
    assert actions[0].metadata["triggering_worker_run_id"] == trigger["triggering_worker_run_id"]


def _planned_task(
    conn,
    config,
    *,
    required_capabilities: list[str] | None = None,
    acceptance_criteria: list[str] | None = None,
) -> tuple[str, str]:
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    project_id = create_project(conn, config, ProjectCreate("Server Project", "Desc", str(config.root)))
    task_id = create_task(
        conn,
        config,
        TaskCreate(
            project_id=project_id,
            title="Update module",
            goal="Update module behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=acceptance_criteria or ["module is updated"],
            required_capabilities=required_capabilities or [],
        ),
    )
    return project_id, task_id


def _approved_sprint_blocker_worker_run(conn, config) -> tuple[str, str, str, str]:
    (config.root / "pkg").mkdir()
    (config.root / "pkg" / "module.py").write_text("def run():\n    return None\n", encoding="utf-8")
    project_id, package_id = make_approved_package(conn, config)
    revision_id = create_architecture_package_revision(
        conn,
        config,
        ArchitecturePackageRevisionCreate(architecture_package_id=package_id),
    )
    plan_id = create_sprint_plan(conn, config, sprint_plan_create(project_id, package_id, revision_id))
    create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=plan_id,
            project_id=project_id,
            title="Update worker module",
            goal="Change worker module behavior",
            owner_role="platform",
            owned_paths=["pkg"],
            acceptance_criteria=["worker module is updated"],
            test_expectations=["pytest tests/integration/test_main_tick.py"],
        ),
    )
    create_capability_check_report(conn, config, CapabilityCheckReportCreate(sprint_plan_id=plan_id))
    approve_sprint_plan(conn, config, plan_id)
    task_id = promote_sprint_task_candidates(conn, config, plan_id)[0]
    map_id = list_codebase_maps(conn, project_id=project_id)[0]["id"]
    scan_codebase_map(conn, config, map_id)
    assemble_task_context(conn, config, task_id)
    transition_task(conn, config, task_id=task_id, new_status="ready")
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            failures=["missing owned path"],
            blocker_report={
                "blocker_type": "missing_owned_path",
                "blocked_on": "asec/new_module.py",
                "evidence": ["tool request would be out of scope"],
                "why_worker_cannot_continue": "The current task owns only pkg.",
                "recommended_repair": "Create a scoped follow-up task.",
                "suggested_task_candidate": {
                    "title": "Add missing owned path for worker repair",
                    "goal": "Allow the repair module to be created safely.",
                    "owner_role": "platform",
                    "owned_paths": ["asec/new_module.py"],
                    "acceptance_criteria": ["repair module path is represented in task scope"],
                    "test_expectations": ["pytest tests/integration/test_main_tick.py"],
                    "dependencies": [f"source_task:{task_id}"],
                    "required_capabilities": ["filesystem_write"],
                    "risk_notes": ["scope expansion requires review"],
                },
            },
        ),
    )
    return project_id, task_id, run_id, plan_id


def _copy_worker_prompt(config):
    source_prompt = Path(__file__).resolve().parents[2] / "prompts" / "general_software_engineer.md"
    (config.prompts_dir / "general_software_engineer.md").write_text(
        source_prompt.read_text(encoding="utf-8"),
        encoding="utf-8",
    )
