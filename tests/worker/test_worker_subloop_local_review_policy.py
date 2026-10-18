from asec.tools.results import ToolExecutionResult
from asec.worker.direct_validation import _failure_message
from asec.worker.subloop_execution import _should_block_repeated_no_change_deferred_parent_retry
from asec.worker.subloop_reviews import classify_local_review_failure, local_review_from_triage
from asec.worker.task_intent import task_intent_metadata
from asec.worker.team_task_plans import worker_team_task_plan


def test_worker_team_task_plan_guides_deferred_parent_slice_validation():
    plan = worker_team_task_plan(
        {
            "id": "team-task-1",
            "sequence": 1,
            "title": "Validate billing anomalies",
            "goal": "Repair the billing anomaly validation failure.",
            "owned_paths": ["billing_platform"],
            "acceptance_criteria": ["billing anomaly validation passes"],
            "test_expectations": ["python -m pytest specs/test_billing.py"],
            "metadata": {"validation_scope": "deferred_parent", "estimated_reads": 2, "estimated_writes": 1},
        },
        parent_plan={"mode": "test"},
    )

    effort_budget = plan["worker_effort_budget"]

    assert effort_budget["validation_scope"] == "deferred_parent"
    assert any("broad parent suite" in rule for rule in effort_budget["rules"])


def test_direct_parent_validation_failure_message_preserves_pytest_evidence():
    message = _failure_message(
        "tool-request-1",
        ToolExecutionResult(
            exit_code=1,
            stdout=(
                "FAILED specs/spec_billing.py::test_anomalies\n"
                "E   AssertionError: expected anomaly to be detected\n"
            ),
            stderr="",
            summary="pytest failed",
            error_class="command_failed",
            duration_ms=25,
        ),
    )

    assert "(command_failed)" in message
    assert "exit_code=1" in message
    assert "FAILED specs/spec_billing.py::test_anomalies" in message
    assert "AssertionError" in message


def test_repeated_no_change_deferred_parent_retries_are_blocked_before_next_model_call():
    attempts = [
        {
            "status": "retry_requested",
            "metadata": {
                "changed_files": [],
                "failure_count": 1,
                "failures": ["FAILED specs/spec_billing.py::test_anomalies"],
                "worker_team_task_metadata": {"validation_scope": "deferred_parent"},
            },
        },
        {
            "status": "retry_requested",
            "metadata": {
                "changed_files": [],
                "failure_count": 1,
                "failures": ["FAILED specs/spec_billing.py::test_anomalies"],
                "worker_team_task_metadata": {"validation_scope": "deferred_parent"},
            },
        },
    ]

    assert _should_block_repeated_no_change_deferred_parent_retry(attempts) is True


def test_no_change_deferred_parent_implementation_retry_is_blocked_before_next_model_call():
    attempts = [
        {
            "status": "retry_requested",
            "metadata": {
                "changed_files": [],
                "failure_count": 0,
                "failures": [],
                "worker_team_task_metadata": {
                    "validation_scope": "deferred_parent",
                    "implementation_pressure": True,
                    "task_intent": {"requires_code_change": True, "requires_implementation": True},
                },
            },
        },
    ]

    assert _should_block_repeated_no_change_deferred_parent_retry(attempts) is True


def test_repeated_deferred_parent_retry_guard_allows_changed_attempts():
    attempts = [
        {
            "status": "retry_requested",
            "metadata": {
                "changed_files": ["billing_platform/core.py"],
                "failure_count": 1,
                "failures": ["FAILED specs/spec_billing.py::test_anomalies"],
                "worker_team_task_metadata": {"validation_scope": "deferred_parent"},
            },
        },
        {
            "status": "retry_requested",
            "metadata": {
                "changed_files": [],
                "failure_count": 1,
                "failures": ["FAILED specs/spec_billing.py::test_anomalies"],
                "worker_team_task_metadata": {"validation_scope": "deferred_parent"},
            },
        },
    ]

    assert _should_block_repeated_no_change_deferred_parent_retry(attempts) is False


def test_local_review_classifies_interrupted_model_as_retryable_transport_failure():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "test_expectations": ["pytest tests/test_models.py"],
                "result": {
                    "changed_files": ["pkg/models.py"],
                    "failures": ["worker model exited with code 130"],
                    "test_status": "not_run",
                    "tests_run": [],
                    "acceptance_criteria_coverage": [],
                    "deliverables": [],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "request_changes"
    assert any("invocation was interrupted before the result package was complete" in finding for finding in review.findings)
    assert any("Retry the interrupted worker slice" in change for change in review.required_changes)
    assert "pytest tests/test_models.py" in review.required_changes[-1]


def test_local_review_accepts_deferred_parent_validation_failure_for_changed_slice():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {
                    "validation_scope": "deferred_parent",
                    "validation_contract": {
                        "parent_acceptance_owned": ["CLI accepts metadata flags"],
                    },
                },
                "test_expectations": ["python -m pytest specs"],
                "result": {
                    "changed_files": ["todo_app/__main__.py"],
                    "failures": ["tool request test-1 failed (command_failed): stdout=full suite still needs later slices"],
                    "test_status": "failed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": ["CLI accepts metadata flags"],
                    "deliverables": [],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert any("parent-suite failures are deferred" in finding for finding in review.findings)
    assert any("validation_contract.parent_acceptance_owned" in finding for finding in review.findings)


def test_local_review_rejects_deferred_failure_when_validation_ownership_is_empty():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {
                    "validation_scope": "deferred_parent",
                    "validation_contract": {
                        "parent_acceptance_owned": [],
                    },
                },
                "test_expectations": ["python -m pytest specs"],
                "result": {
                    "changed_files": ["billing_platform/domain.py"],
                    "failures": [
                        "tool request test-1 failed (command_failed): stdout=negative_balance anomaly appeared outside this slice"
                    ],
                    "test_status": "failed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": ["domain models changed"],
                    "deliverables": [],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "request_changes"
    assert any("Resolve worker-reported failures" in change for change in review.required_changes)


def test_local_review_defers_full_suite_failure_for_nonfinal_changed_slice():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {"validation_scope": "slice"},
                "test_expectations": ["focused slice validation"],
                "result": {
                    "changed_files": ["todo_app/core.py"],
                    "failures": ["tool request test-1 failed (command_failed): stdout=full parent suite still needs later slices"],
                    "test_status": "not_run",
                    "tests_run": [],
                    "acceptance_criteria_coverage": ["New tasks can store optional due_date and priority values."],
                    "deliverables": [],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert any("parent-suite failures are deferred" in finding for finding in review.findings)


def test_local_review_accepts_stale_blocker_for_deferred_parent_changed_slice():
    triage = {
        "recommended_action": "needs_follow_up_candidate",
        "reason": "structured blocker report needs an engineering-lead follow-up proposal",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {"validation_scope": "deferred_parent"},
                "test_expectations": ["python -m pytest specs"],
                "result": {
                    "changed_files": ["expense_splitter/__init__.py"],
                    "failures": [
                        "tool request test-1 failed (command_failed): stdout=settlements and CLI still need later slices"
                    ],
                    "test_status": "failed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": ["Balances are computed"],
                    "deliverables": [],
                    "blocker_report": {
                        "blocker_type": "other",
                        "blocked_on": "supervisor execution of requested tools",
                    },
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert any("parent-suite failures are deferred" in finding for finding in review.findings)


def test_local_review_does_not_defer_parent_validation_without_changed_files():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {"validation_scope": "deferred_parent"},
                "test_expectations": ["python -m pytest specs"],
                "result": {
                    "changed_files": [],
                    "failures": ["tool request test-1 failed (command_failed): stdout=full suite failed"],
                    "test_status": "failed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": [],
                    "deliverables": [],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "request_changes"
    assert any("Provide passing test evidence" in change for change in review.required_changes)


def test_local_review_does_not_defer_collection_import_errors():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {"validation_scope": "deferred_parent"},
                "test_expectations": ["python -m pytest specs"],
                "result": {
                    "changed_files": ["todo_app/core.py"],
                    "failures": [
                        "tool request test-1 failed (command_failed): ImportError while importing test module; "
                        "ERROR collecting specs/spec_todo_upgrade.py"
                    ],
                    "test_status": "failed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": ["core code changed"],
                    "deliverables": [],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "request_changes"
    assert any("Resolve worker-reported failures" in change for change in review.required_changes)


def test_local_review_accepts_deferred_no_change_verification_after_prior_slice():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker submitted structured deliverables for implementation review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "worker_run_metadata": {"validation_scope": "deferred_parent"},
                "test_expectations": ["python -m pytest specs"],
                "result": {
                    "changed_files": [],
                    "failures": [
                        "result_contract_error: deliverable D1 claimed satisfied code_change without recorded changed files",
                        "result_contract_error: deliverable D2 claimed satisfied test_change without recorded changed files",
                    ],
                    "test_status": "passed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": ["existing implementation already renders metadata"],
                    "deliverables": [
                        {
                            "id": "D1",
                            "type": "code_change",
                            "required": True,
                            "status": "unsatisfied",
                            "evidence": [],
                        }
                    ],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert "verification-only deferred slice" in review.architecture_alignment


def test_local_review_failure_classifier_names_nonblocking_analysis_failures():
    result = {
        "changed_files": [],
        "deliverables": [
            {
                "id": "D1",
                "type": "analysis_report",
                "required": True,
                "status": "satisfied",
                "evidence": [{"type": "report", "status": "satisfied"}],
            }
        ],
    }

    classification = classify_local_review_failure(
        "No focused tests were run for successful analysis-only deliverables.",
        result,
    )

    assert classification.nonblocking_analysis_failure is True
    assert classification.has_changed_files is False
    assert classification.has_only_analysis_deliverables is True
    assert classification.matched_nonblocking_reason == "analysis_result_without_focused_tests"


def test_local_review_does_not_require_asec_coverage_for_external_repo_benchmark():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {
            "coverage": {
                "command": [],
                "status": "repo_specific_command_required",
                "minimum_percent": None,
            }
        },
        "related_work_packet": {
            "subject": {
                "result": {
                    "changed_files": ["pkg/module.py"],
                    "failures": [],
                    "test_status": "passed",
                    "tests_run": ["python -m pytest pkg -q"],
                    "acceptance_criteria_coverage": ["external module is updated"],
                    "deliverables": [
                        {
                            "id": "D1",
                            "type": "code_change",
                            "required": True,
                            "status": "satisfied",
                            "evidence": [
                                {"type": "changed_file", "ref": "pkg/module.py", "status": "passed"},
                                {"type": "test_result", "ref": "python -m pytest pkg -q", "status": "passed"},
                            ],
                        }
                    ],
                }
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert not any("--cov=asec" in change for change in review.required_changes)


def test_local_review_accepts_corrected_analysis_only_tool_contract_history():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "result": {
                    "changed_files": [],
                    "failures": [
                        "schema_invalid read_file request was corrected and not used as completion evidence",
                        "No focused tests were run for successful analysis-only deliverables.",
                    ],
                    "test_status": "blocked",
                    "tests_run": [],
                    "acceptance_criteria_coverage": ["repo maintainability findings were reported"],
                    "deliverables": [
                        {
                            "id": "D1",
                            "type": "analysis_report",
                            "required": True,
                            "status": "satisfied",
                            "evidence": [
                                {
                                    "type": "report",
                                    "ref": "worker_result.notes",
                                    "status": "satisfied",
                                    "summary": "Reported maintainability findings without changing code.",
                                }
                            ],
                        }
                    ],
                }
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert review.tests_reviewed == ["no tests run because no code changed"]


def test_local_review_accepts_corrected_tool_contract_history_after_passing_code_validation():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "result": {
                    "changed_files": ["config_merge/core.py", "config_merge/__main__.py"],
                    "failures": [
                        "tool_contract_error: invalid edit_file request was corrected and not used as completion evidence",
                    ],
                    "test_status": "passed",
                    "tests_run": ["python -m pytest specs"],
                    "acceptance_criteria_coverage": ["config merge behavior is repaired"],
                    "deliverables": [
                        {
                            "id": "D1",
                            "type": "code_change",
                            "required": True,
                            "status": "satisfied",
                            "evidence": [
                                {"type": "changed_file", "ref": "config_merge/core.py", "status": "passed"},
                                {"type": "test_result", "ref": "python -m pytest specs", "status": "passed"},
                            ],
                        }
                    ],
                }
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert review.tests_reviewed == ["python -m pytest specs"]


def test_local_review_accepts_assessment_report_without_code_or_tests():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "title": "Assess parser candidate files",
                "goal": "Locate files that may contain parser wiring and report the findings.",
                "result": {
                    "changed_files": [],
                    "failures": [],
                    "test_status": "not_run",
                    "tests_run": [],
                    "acceptance_criteria_coverage": ["candidate files are identified"],
                    "deliverables": [
                        {
                            "id": "D1",
                            "type": "analysis_report",
                            "required": True,
                            "status": "satisfied",
                            "evidence": [
                                {
                                    "type": "report",
                                    "ref": "worker_result.notes",
                                    "status": "satisfied",
                                    "summary": "Found pkg/parser.py as the candidate file.",
                                }
                            ],
                        }
                    ],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "approve"
    assert review.tests_reviewed == ["no tests run because no code changed"]


def test_local_review_retries_discovery_only_no_change_for_implementation_slice():
    triage = {
        "recommended_action": "implementation_review",
        "reason": "worker result is ready for local review",
        "repo_regression_benchmarks": {},
        "related_work_packet": {
            "subject": {
                "title": "Refactor parser candidate files",
                "goal": "Locate files that may contain parser wiring before implementing the parser refactor.",
                "metadata": {
                    "task_intent": task_intent_metadata(
                        task_kind="implementation",
                        deliverable_types=["code_change"],
                        estimated_writes=1,
                        requires_code_change=True,
                        allows_no_change=False,
                        requires_discovery=True,
                        scope_kind="implementation_slice",
                    )
                },
                "result": {
                    "changed_files": [],
                    "failures": [],
                    "test_status": "not_run",
                    "tests_run": [],
                    "acceptance_criteria_coverage": ["candidate files are identified"],
                    "deliverables": [
                        {
                            "id": "D1",
                            "type": "analysis_report",
                            "required": True,
                            "status": "satisfied",
                            "evidence": [
                                {
                                    "type": "report",
                                    "ref": "worker_result.notes",
                                    "status": "satisfied",
                                    "summary": "Found pkg/parser.py as the candidate file.",
                                }
                            ],
                        }
                    ],
                },
            }
        },
    }

    review = local_review_from_triage("worker-run-1", triage)

    assert review.verdict == "request_changes"
    assert any("Do not complete implementation/refactor work" in change for change in review.required_changes)
