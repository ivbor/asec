import json
from pathlib import Path


FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "benchmark_tasks"

EXPECTED_FIXTURES = {
    "notes_search_upgrade": ("benchmark_compact_10k", 7000, 10000, 20000),
    "implementation_requires_supervised_edit": ("benchmark_contract_20k", 10000, 20000, 40000),
    "config_merge_upgrade": ("benchmark_intermediate_70k", 45000, 70000, 100000),
    "workflow_rules_engine": ("benchmark_intermediate_120k", 90000, 120000, 160000),
    "audit_log_upgrade": ("benchmark_intermediate_140k", 90000, 140000, 220000),
    "marketplace_ops_scaleout": ("benchmark_expensive_180k", 120000, 180000, 280000),
    "plugin_registry_service": ("benchmark_large_500k", 350000, 500000, 650000),
    "enterprise_billing_stress": ("benchmark_stress_600k", 450000, 600000, 750000),
}


def test_benchmark_task_fixtures_are_well_formed():
    for fixture_name, (fixture_kind, band_min, band_target, band_max) in EXPECTED_FIXTURES.items():
        fixture_dir = FIXTURE_ROOT / fixture_name
        task = json.loads((fixture_dir / "task.json").read_text(encoding="utf-8"))

        assert task["kind"] == fixture_kind
        assert task["title"].strip()
        assert task["task"].strip()
        assert task["owned_paths"]
        assert "specs" not in task["owned_paths"]
        assert task["acceptance_criteria"]
        assert task["test_expectations"] == ["python -m pytest specs"]

        band = task["benchmark"]["expected_token_band"]
        assert band == {"min": band_min, "target": band_target, "max": band_max}
        assert band["min"] <= band["target"] <= band["max"]
        assert task["benchmark"]["size_label"].strip()
        assert task["benchmark"]["purpose"].strip()

        target_repo = fixture_dir / "target_repo"
        pytest_ini = target_repo / "pytest.ini"
        assert pytest_ini.exists()
        assert "python_files = spec_*.py" in pytest_ini.read_text(encoding="utf-8")
        assert list((target_repo / "specs").glob("spec_*.py"))


def test_benchmark_task_token_ladder_covers_intermediate_and_stress_ranges():
    bands = []
    for fixture_name in EXPECTED_FIXTURES:
        task = json.loads((FIXTURE_ROOT / fixture_name / "task.json").read_text(encoding="utf-8"))
        bands.append(task["benchmark"]["expected_token_band"])

    assert [band["target"] for band in bands] == sorted(band["target"] for band in bands)
    assert any(band["min"] <= 10000 <= band["max"] for band in bands)
    assert any(band["min"] <= 20000 <= band["max"] for band in bands)
    assert any(band["min"] <= 70000 <= band["max"] for band in bands)
    assert any(band["min"] <= 120000 <= band["max"] for band in bands)
    assert any(band["min"] <= 140000 <= band["max"] for band in bands)
    assert any(band["min"] <= 180000 <= band["max"] for band in bands)
    assert any(band["min"] <= 500000 <= band["max"] for band in bands)
    assert any(band["min"] <= 600000 <= band["max"] for band in bands)


def test_expensive_scaleout_fixture_is_opt_in_until_calibrated():
    task = json.loads((FIXTURE_ROOT / "marketplace_ops_scaleout" / "task.json").read_text(encoding="utf-8"))

    assert task["benchmark"]["run_by_default"] is False
    assert task["benchmark"]["calibration_status"] == "uncalibrated"


def test_expensive_stress_fixture_is_not_run_by_default():
    task = json.loads((FIXTURE_ROOT / "enterprise_billing_stress" / "task.json").read_text(encoding="utf-8"))

    assert task["benchmark"]["run_by_default"] is False
    assert task["benchmark"]["calibration_status"] == "passed_live_run"


def test_supervised_edit_contract_fixture_requires_changed_file_evidence():
    task = json.loads((FIXTURE_ROOT / "implementation_requires_supervised_edit" / "task.json").read_text(encoding="utf-8"))

    assert "supervised edit" in task["task"]
    assert "changed_files records widget_status/core.py" in task["acceptance_criteria"]
    assert task["benchmark"]["run_by_default"] is False
    assert task["benchmark"]["calibration_status"] == "contract_fixture"
