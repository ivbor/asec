from asec.model_clients.selection import suggest_model_selection


def test_model_selection_suggests_fast_for_small_docs_task():
    selection = suggest_model_selection(
        "Fix a typo in the README docs.",
        available_models={"fast": "fast-model", "balanced": "balanced-model", "deep": "deep-model"},
    )

    assert selection.model_tier == "fast"
    assert selection.reasoning_effort == "low"
    assert selection.model == "fast-model"
    assert any("small-task signals" in reason for reason in selection.reasons)


def test_model_selection_suggests_deep_for_broad_architecture_task():
    selection = suggest_model_selection(
        "Build a greenfield plugin SDK with API storage migrations, auth, concurrency, benchmarks, and docs.",
        available_models={"fast": "fast-model", "balanced": "balanced-model", "deep": "deep-model"},
    )

    assert selection.model_tier == "deep"
    assert selection.reasoning_effort == "high"
    assert selection.model == "deep-model"
    assert selection.confidence > 0.7
    assert any("high-complexity signals" in reason for reason in selection.reasons)


def test_model_selection_keeps_balanced_when_no_catalog_is_supplied():
    selection = suggest_model_selection("Fix worker tool handling and update tests.")

    assert selection.model_tier == "balanced"
    assert selection.reasoning_effort == "medium"
    assert selection.model is None
