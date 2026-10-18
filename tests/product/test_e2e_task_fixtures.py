import json
from pathlib import Path


FIXTURE_ROOT = Path(__file__).resolve().parents[2] / "fixtures" / "e2e_tasks"


def test_e2e_task_fixtures_are_well_formed():
    expected = {
        "simple_bug": "simple_bugfix",
        "substantial_upgrade": "substantial_upgrade",
        "greenfield_from_scratch": "greenfield_from_client_description",
        "parent_worker_decomposition": "parent_worker_decomposition",
    }

    for fixture_name, fixture_kind in expected.items():
        fixture_dir = FIXTURE_ROOT / fixture_name
        task = json.loads((fixture_dir / "task.json").read_text(encoding="utf-8"))

        assert task["kind"] == fixture_kind
        assert task["title"].strip()
        assert task["task"].strip()
        assert task["owned_paths"]
        assert "specs" not in task["owned_paths"]
        assert task["acceptance_criteria"]
        assert task["test_expectations"] == ["python -m pytest specs"]
        assert (fixture_dir / "target_repo" / "pytest.ini").exists()
        assert list((fixture_dir / "target_repo" / "specs").glob("spec_*.py"))
