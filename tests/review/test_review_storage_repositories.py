from asec.control.projects import create_project
from asec.control.tasks import create_task
from asec.review.models import CodeAuditCreate, FailureCreate, FailureReportCreate, MergeReadinessCreate
from asec.control.models import ProjectCreate, TaskCreate
from asec.planning.models import SprintTaskCandidateCreate
from asec.review.models import PostMergeValidationCreate
from asec.worker.models import WorkerResultCreate, WorkerRunCreate
from asec.planning.sprint_tasks import create_sprint_task_candidate
from asec.review.code_audits import create_code_audit
from asec.review.engineering_lead import ensure_worker_blocker_follow_up_relation
from asec.review.failure_triage import create_failure_report
from asec.review.failures import create_failure
from asec.review.merge_readiness import create_deterministic_merge_readiness_check, create_merge_readiness_check
from asec.review.post_merge import create_post_merge_validation
from asec.review.quality_benchmarks import define_initial_project_quality_benchmarks
from asec.review.reconciliation import create_reconciliation_proposal_from_failure_report
from asec.review.storage.repositories.code_audits import get_code_audit as get_code_audit_row
from asec.review.storage.repositories.engineering_lead import get_worker_blocker_follow_up_by_candidate
from asec.review.storage.repositories.engineering_lead import get_worker_blocker_follow_up_candidate_for_run
from asec.review.storage.repositories.engineering_lead import list_other_worker_run_ids
from asec.review.storage.repositories.engineering_lead import list_sprint_task_candidates_for_project
from asec.review.storage.repositories.failure_reports import get_failure_report as get_failure_report_row
from asec.review.storage.repositories.failures import get_failure as get_failure_row
from asec.review.storage.repositories.merge_readiness import get_merge_readiness_check as get_merge_readiness_check_row
from asec.review.storage.repositories.reconciliation import get_reconciliation_proposal_by_failure_report
from asec.review.storage.repositories.review_controls import get_post_merge_validation as get_post_merge_validation_row
from asec.review.storage.repositories.review_controls import get_project_quality_benchmark as get_quality_benchmark_row
from asec.worker.workers import create_worker_run, submit_worker_result
from tests.review.test_engineering_lead_nodes import blocker_report
from tests.review.test_merge_readiness import create_accepted_worker_run
from tests.review.test_reconciliation import sprint_plan_for_project
from tests.worker.test_workers import create_ready_task_with_context


def test_code_audit_repository_reads_created_audit(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Audit Repo", "Desc", "."))
    audit_id = create_code_audit(
        conn,
        config,
        CodeAuditCreate(
            project_id=project_id,
            reviewer_role="engineering_lead",
            verdict="no_action_needed",
            summary="Repository boundary smoke test.",
            changed_files_reviewed=["asec/module.py"],
        ),
    )

    row = get_code_audit_row(conn, audit_id)

    assert row["project_id"] == project_id
    assert row["verdict"] == "no_action_needed"


def test_merge_readiness_repository_reads_created_check(conn, config):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    check_id = create_merge_readiness_check(
        conn,
        config,
        MergeReadinessCreate(
            worker_run_id=run_id,
            engineering_review_id=review_id,
            operator_decision_id=approval_id,
            status="pending",
            blocking_reasons=["waiting for deterministic gate"],
        ),
    )

    row = get_merge_readiness_check_row(conn, check_id)

    assert row["project_id"] == project_id
    assert row["task_id"] == task_id
    assert row["worker_run_id"] == run_id


def test_review_controls_repository_reads_benchmark_and_post_merge_validation(conn, config):
    project_id, task_id, run_id, review_id, approval_id = create_accepted_worker_run(conn, config)
    benchmark_id = define_initial_project_quality_benchmarks(conn, config, project_id=project_id)
    check_id = create_deterministic_merge_readiness_check(
        conn,
        config,
        worker_run_id=run_id,
        engineering_review_id=review_id,
        operator_decision_id=approval_id,
    )
    validation_id = create_post_merge_validation(
        conn,
        config,
        PostMergeValidationCreate(
            merge_readiness_check_id=check_id,
            commit_ref="abc123",
            commands_run=["pytest tests/review/test_post_merge.py"],
            status="passed",
            failures=[],
        ),
    )

    benchmark = get_quality_benchmark_row(conn, project_id=project_id, name="repo_regression_coverage")
    validation = get_post_merge_validation_row(conn, validation_id)

    assert benchmark["id"] == benchmark_id
    assert validation["project_id"] == project_id
    assert validation["task_id"] == task_id
    assert validation["worker_run_id"] == run_id


def test_reconciliation_repository_reads_created_proposal(conn, config):
    project_id, task_id, *_ = create_accepted_worker_run(conn, config)
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)
    failure_report_id = create_failure_report(
        conn,
        config,
        FailureReportCreate(
            project_id=project_id,
            task_id=task_id,
            source_type="test",
            failure_class="merge_conflict",
            severity="high",
            summary="Conflict needs reconciliation.",
            recommended_action="create_reconciliation_task",
        ),
    )
    candidate_id = create_reconciliation_proposal_from_failure_report(
        conn,
        config,
        failure_report_id=failure_report_id,
        sprint_plan_id=sprint_plan_id,
    )

    row = get_reconciliation_proposal_by_failure_report(conn, failure_report_id)

    assert row["sprint_task_candidate_id"] == candidate_id


def test_failure_repository_reads_created_failure(conn, config):
    project_id = create_project(conn, config, ProjectCreate("Failure Repo", "Desc", "."))
    task_id = create_task(
        conn,
        config,
        TaskCreate(project_id, "Task", "Do it", "engineer", ["asec"], ["works"]),
    )
    failure_id = create_failure(
        conn,
        FailureCreate(
            task_id=task_id,
            category="test_failure",
            summary="Tests failed.",
            resolution_strategy="retry_same_task",
        ),
        config=config,
    )

    row = get_failure_row(conn, failure_id)

    assert row["task_id"] == task_id
    assert row["category"] == "test_failure"


def test_failure_report_repository_reads_created_report(conn, config):
    project_id, task_id, *_ = create_accepted_worker_run(conn, config)
    report_id = create_failure_report(
        conn,
        config,
        FailureReportCreate(
            project_id=project_id,
            task_id=task_id,
            source_type="test",
            failure_class="test_failure",
            severity="high",
            summary="Tests did not run.",
            recommended_action="retry",
        ),
    )

    row = get_failure_report_row(conn, report_id)

    assert row["project_id"] == project_id
    assert row["task_id"] == task_id
    assert row["failure_class"] == "test_failure"


def test_engineering_lead_repository_reads_related_work_and_blocker_links(conn, config):
    project_id, task_id, _ = create_ready_task_with_context(conn, config)
    sprint_plan_id = sprint_plan_for_project(conn, config, project_id)
    run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    other_run_id = create_worker_run(conn, config, WorkerRunCreate(task_id=task_id))
    submit_worker_result(
        conn,
        config,
        WorkerResultCreate(
            worker_run_id=run_id,
            test_status="blocked",
            blocker_report=blocker_report(task_id),
        ),
    )
    candidate_id = create_sprint_task_candidate(
        conn,
        config,
        SprintTaskCandidateCreate(
            sprint_plan_id=sprint_plan_id,
            project_id=project_id,
            title="Resolve worker blocker",
            goal="Create a narrow follow-up for the worker blocker.",
            owner_role="platform",
            owned_paths=["asec/workers.py"],
            acceptance_criteria=["blocker can be retried"],
            test_expectations=["pytest tests/test_workers.py"],
        ),
    )

    ensure_worker_blocker_follow_up_relation(
        conn,
        config,
        worker_run_id=run_id,
        sprint_task_candidate_id=candidate_id,
    )

    assert [row["id"] for row in list_other_worker_run_ids(conn, project_id=project_id, worker_run_id=run_id)] == [
        other_run_id
    ]
    assert list_sprint_task_candidates_for_project(conn, project_id)[0]["id"] == candidate_id
    assert get_worker_blocker_follow_up_by_candidate(
        conn, worker_run_id=run_id, sprint_task_candidate_id=candidate_id
    )["sprint_task_candidate_id"] == candidate_id
    assert get_worker_blocker_follow_up_candidate_for_run(conn, run_id)["id"] == candidate_id
