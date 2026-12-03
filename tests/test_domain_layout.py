from __future__ import annotations

from pathlib import Path


def test_test_directories_match_runtime_domains() -> None:
    runtime_domains = {
        path.name
        for path in Path("asec").iterdir()
        if path.is_dir() and not path.name.startswith("__") and path.name != "prompt_contracts"
    }
    test_domains = {
        path.name
        for path in Path("tests").iterdir()
        if path.is_dir() and not path.name.startswith("__") and path.name not in {"core", "integration", "model_calls", "prompt_contracts"}
    }
    if Path("tests/core").is_dir():
        test_domains.add("runtime")

    # Application and ports are composition boundaries exercised through the
    # core/interface suites rather than one-to-one domain directories.
    assert runtime_domains - {"application", "ports"} <= test_domains


def test_model_call_tests_do_not_use_eval_folder_language() -> None:
    model_call_dirs = {path.name for path in Path("tests/model_calls").iterdir() if path.is_dir()}

    assert "evals" not in model_call_dirs
    assert "runners" not in model_call_dirs
    assert "scoring" not in model_call_dirs
    assert {"fixtures", "records", "execution_helpers", "output_checks"} <= model_call_dirs
