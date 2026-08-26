from asec.worker.task_intent import classify_task_intent_metadata, task_intent_metadata


def test_task_intent_metadata_classifies_implementation_slice():
    intent = task_intent_metadata(
        task_kind="refactor",
        deliverable_types=["code_change", "test_change"],
        estimated_writes=2,
        requires_code_change=None,
        allows_no_change=False,
        requires_discovery=True,
        scope_kind="implementation_slice",
    )
    classification = classify_task_intent_metadata(intent)

    assert classification.source == "metadata"
    assert classification.requires_implementation is True
    assert classification.discovery_only is False
    assert classification.has_discovery_activity is True
    assert classification.file_location_only is False
    assert intent["requires_implementation"] is True


def test_task_intent_metadata_flags_file_location_only_scope():
    intent = task_intent_metadata(
        task_kind="file_location",
        deliverable_types=[],
        estimated_writes=0,
        requires_code_change=False,
        allows_no_change=False,
        requires_discovery=True,
        scope_kind="file_location_only",
    )
    classification = classify_task_intent_metadata(intent)

    assert classification.source == "metadata"
    assert classification.requires_implementation is False
    assert classification.discovery_only is True
    assert classification.file_location_only is True


def test_task_intent_metadata_keeps_contract_analysis_out_of_file_location_only():
    intent = task_intent_metadata(
        task_kind="analysis",
        deliverable_types=["analysis_report"],
        estimated_writes=0,
        requires_code_change=False,
        allows_no_change=False,
        requires_discovery=True,
        scope_kind="analysis_slice",
    )
    classification = classify_task_intent_metadata(intent)

    assert classification.source == "metadata"
    assert classification.requires_implementation is False
    assert classification.discovery_only is True
    assert classification.file_location_only is False
    assert classification.audit_or_report is True


def test_task_intent_metadata_allows_explicit_no_change_decision():
    intent = task_intent_metadata(
        task_kind="verification",
        deliverable_types=["no_change_decision"],
        estimated_writes=0,
        requires_code_change=False,
        allows_no_change=True,
        requires_discovery=True,
        scope_kind="analysis_slice",
    )
    classification = classify_task_intent_metadata(intent)

    assert classification.source == "metadata"
    assert classification.requires_implementation is False
    assert classification.discovery_only is False
    assert classification.audit_or_report is True
