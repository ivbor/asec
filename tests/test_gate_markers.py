from __future__ import annotations

from pathlib import Path

from tests.support.gate_markers import classify_test_item, relative_node_path


def test_gate_markers_classify_domain_tests_as_unit() -> None:
    assert classify_test_item("tests/worker/test_workers.py", "test_worker_run") == {"unit"}


def test_gate_markers_classify_interface_gui_as_contract_and_gui() -> None:
    assert classify_test_item("tests/interfaces/test_gui.py", "test_dashboard") == {"contract", "gui"}


def test_gate_markers_classify_live_product_tests_as_product_slow_and_live_model() -> None:
    assert classify_test_item(
        "tests/product/test_live_e2e_task_execution.py",
        "test_live_codex_executes_e2e_task_fixtures",
    ) == {"product", "slow", "live_model"}


def test_gate_markers_classify_model_call_modes() -> None:
    replay = classify_test_item("tests/model_calls/test_pm_model_calls.py", "test_pm_replay_valid")
    dry_run = classify_test_item("tests/model_calls/test_pm_model_calls.py", "test_pm_live_dry_run_records_outputs")
    assert replay == {"contract", "replay_model"}
    assert dry_run == {"contract", "dry_run_model"}


def test_gate_markers_classify_postgres_adapter_and_backend() -> None:
    assert classify_test_item("tests/storage/test_postgres_adapter.py", "test_adapter") == {"postgres"}
    assert "postgres" in classify_test_item("tests/worker/test_workers.py", "test_worker_run", postgres_backend=True)


def test_relative_node_path_prefers_repo_relative_paths() -> None:
    root = Path("/repo")
    assert relative_node_path(root, root / "tests" / "test_example.py") == "tests/test_example.py"
    assert relative_node_path(root, Path("/other/test_example.py")) == "/other/test_example.py"
