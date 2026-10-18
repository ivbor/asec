from asec.policies import blocker_type_from_text, retry_policy_for_blocker
from asec.monitoring.artifacts import write_artifact
from asec.worker.dispatch_team_results import _team_task_blocker
from asec.worker.team_results import _task_retry_policy_with_model, _worker_team_parent_review_payload
from asec.model_clients.base import ModelResponse
from types import SimpleNamespace
import asyncio


def task_retry_policy_with_model(*args, **kwargs):
    return asyncio.run(_task_retry_policy_with_model(*args, **kwargs))


def worker_team_parent_review_payload(*args, **kwargs):
    return asyncio.run(_worker_team_parent_review_payload(*args, **kwargs))


def test_retry_policy_routes_requirements_to_pm():
    policy = retry_policy_for_blocker("unclear_requirements")

    assert policy.mode == "pm_clarification"
    assert policy.owner == "pm"
    assert policy.retryable is False


def test_retry_policy_routes_validation_after_changes_to_validation_only():
    policy = retry_policy_for_blocker("test_failure", prior_changes=True)

    assert policy.mode == "validation_only"
    assert policy.owner == "worker_team"


def test_retry_policy_routes_scope_and_merge_blockers_differently():
    assert retry_policy_for_blocker("scope_too_large").mode == "replan"
    assert retry_policy_for_blocker("merge_conflict").mode == "reconciliation"


def test_legacy_blocker_text_is_normalized():
    assert blocker_type_from_text("tool_contract_error: invalid edit_file request") == "tool_contract_error"
    assert blocker_type_from_text("worker reported test_failure") == "test_failure"


def test_unknown_blocker_is_not_retried_automatically():
    policy = retry_policy_for_blocker("new_blocker_type")

    assert policy.mode == "human_review"
    assert policy.owner == "operator"
    assert policy.retryable is False


def test_failed_test_command_is_classified_as_test_failure():
    policy = retry_policy_for_blocker(
        blocker_text="tool request failed (command_failed): FAIL src/App.test.js\nTest Suites: 1 failed"
    )

    assert policy.blocker_type == "test_failure"
    assert policy.mode == "same_slice"


def test_zero_selected_pytest_is_validation_contract_error():
    text = "tool request failed (command_failed): collected 3 items / 3 deselected / 0 selected; exit_code=5"
    policy = retry_policy_for_blocker(blocker_text=text)

    assert blocker_type_from_text(text) == "validation_contract_error"
    assert policy.blocker_type == "validation_contract_error"
    assert policy.mode == "validation_only"
    assert policy.owner == "worker_team"


def test_worker_model_exit_is_retryable_transport_failure():
    policy = retry_policy_for_blocker(blocker_text="worker model exited with code 1")

    assert blocker_type_from_text("worker model exited with code 1") == "transport_failure"
    assert policy.blocker_type == "transport_failure"
    assert policy.mode == "same_slice"
    assert policy.owner == "worker_team"
    assert policy.retryable is True


def test_model_classified_missing_export_selects_implementation_repair(conn, config):
    class Classifier:
        async def complete(self, request):
            return ModelResponse(
                content='{"failure_subtype":"missing_export","reason":"the imported function is not exported"}',
                exit_code=0,
                model="fake-classifier",
            )

    policy = task_retry_policy_with_model(
        {
            "title": "Verify frontend task",
            "blocker": "TypeError: fetchExcelTypes is not a function",
            "metadata": {"prior_changed_files": ["frontend/src/components/useFileUpload.js"]},
        },
        client=Classifier(),
        conn=conn,
        config=config,
        actor="team_lead",
        project_id="project-1",
        task_id="task-1",
    )

    assert policy.mode == "implementation_repair"
    assert policy.blocker_type == "implementation_repair"


def test_repo_local_django_test_setup_failure_stays_with_worker_team():
    policy = retry_policy_for_blocker(
        blocker_text="django.core.exceptions.AppRegistryNotReady: Apps aren't loaded yet"
    )

    assert policy.mode == "implementation_repair"
    assert policy.owner == "worker_team"


def test_parent_review_keeps_model_exit_as_retryable_same_slice():
    review = worker_team_parent_review_payload(
        worker_team_id="team-1",
        task_id="parent-task",
        project_id="project-1",
        team_status="failed",
        final_result_ref="result-1",
        team_tasks=[
            {
                "id": "internal-1",
                "sequence": 1,
                "title": "compact repair",
                "status": "failed",
                "worker_subloop_id": "subloop-1",
                "result_ref": "worker-result",
                "blocker": "worker model exited with code 1",
                "metadata": {"estimated_writes": 0},
            }
        ],
    )

    policy = review["retry_policies"]["internal-1"]
    assert review["recommended_action"] == "continue_some"
    assert policy["blocker_type"] == "transport_failure"
    assert policy["mode"] == "same_slice"
    assert policy["retryable"] is True


def test_structured_blocker_type_is_propagated_from_worker_artifact(conn, config):
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        {"blocker_report": {"blocker_type": "missing_owned_path"}},
        created_by="worker",
    )

    blocker = _team_task_blocker(
        conn,
        config,
        SimpleNamespace(result_ref=result_ref, failures=["worker stopped"]),
    )

    assert blocker == "blocker_type:missing_owned_path; worker stopped"


def test_zero_selected_pytest_overrides_structured_dependency_blocker(conn, config):
    result_ref = write_artifact(
        conn,
        config,
        "worker_result",
        {"blocker_report": {"blocker_type": "dependency_blocked"}},
        created_by="worker",
    )

    blocker = _team_task_blocker(
        conn,
        config,
        SimpleNamespace(
            result_ref=result_ref,
            failures=[
                "tool request failed (command_failed): collected 3 items / 3 deselected / 0 selected; exit_code=5"
            ],
        ),
    )

    assert blocker.startswith("blocker_type:validation_contract_error;")
