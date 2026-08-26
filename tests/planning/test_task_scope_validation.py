from pathlib import Path

import pytest

from asec.planning.sprint_tasks import _validate_concrete_owned_paths


def test_sprint_task_scope_is_validated_against_target_repo(tmp_path: Path):
    (tmp_path / "excel_parcer" / "excel_parcer").mkdir(parents=True)
    (tmp_path / "excel_parcer" / "excel_parcer" / "models.py").write_text("", encoding="utf-8")

    _validate_concrete_owned_paths(tmp_path, ["excel_parcer/excel_parcer/models.py"])


def test_sprint_task_scope_rejects_prose_as_path(tmp_path: Path):
    with pytest.raises(ValueError, match="not a concrete repository path"):
        _validate_concrete_owned_paths(tmp_path, ["database models and migrations"])
