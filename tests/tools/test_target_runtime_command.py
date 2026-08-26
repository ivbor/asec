from pathlib import Path

import pytest

from asec.tools.adapters.test_command import _resolve_python_command


def _target_root(tmp_path: Path) -> Path:
    executable = tmp_path / ".asec/runtime/.venv/bin/python"
    executable.parent.mkdir(parents=True)
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    (tmp_path / ".asec").mkdir(exist_ok=True)
    return tmp_path


def test_python_test_command_uses_target_runtime_interpreter(tmp_path: Path) -> None:
    root = _target_root(tmp_path)

    command = _resolve_python_command([".venv/bin/python", "-m", "pytest"], root, True)

    assert command == [str(root / ".asec/runtime/.venv/bin/python"), "-m", "pytest"]


def test_target_command_does_not_silently_fallback_when_target_runtime_is_missing(tmp_path: Path) -> None:
    (tmp_path / ".asec").mkdir()

    with pytest.raises(RuntimeError, match="target runtime unavailable"):
        _resolve_python_command([".venv/bin/python", "-m", "pytest"], tmp_path, True)


def test_non_target_workspace_keeps_asec_python_fallback(tmp_path: Path) -> None:
    command = _resolve_python_command([".venv/bin/python", "-m", "pytest"], tmp_path)

    assert command[0].endswith("/python")
