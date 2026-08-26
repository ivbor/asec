from asec.policies import blocker_type_from_text, retry_policy_for_blocker
from asec.monitoring.artifacts import write_artifact
from asec.worker.dispatch_team_results import _team_task_blocker
from asec.worker.team_results import _task_retry_policy_with_model
from asec.model_clients.base import ModelResponse
from types import SimpleNamespace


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


def test_model_classified_missing_export_selects_implementation_repair(conn, config):
    class Classifier:
        def complete(self, request):
            return ModelResponse(
                content='{"failure_subtype":"missing_export","reason":"the imported function is not exported"}',
                exit_code=0,
                model="fake-classifier",
            )

    policy = _task_retry_policy_with_model(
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
