import asyncio
import sys

from asec.tools.adapters.command_runner import run_command


def test_run_command_classifies_missing_python_module_as_dependency_blocked(tmp_path):
    result = asyncio.run(
        run_command(
            [sys.executable, "-c", "import module_that_is_not_installed"],
            tmp_path,
            timeout=10,
        )
    )

    assert result.exit_code != 0
    assert result.error_class == "dependency_blocked"
    assert result.summary == "required command dependency is unavailable"
    assert "No module named" in result.stderr


def test_run_command_classifies_stdout_reported_missing_module_as_dependency_blocked(tmp_path):
    result = asyncio.run(
        run_command(
            [sys.executable, "-c", "import sys; print(\"ModuleNotFoundError: No module named 'pandas'\"); sys.exit(1)"],
            tmp_path,
            timeout=10,
        )
    )

    assert result.exit_code == 1
    assert result.error_class == "dependency_blocked"


def test_run_command_keeps_missing_local_package_as_command_failure(tmp_path):
    (tmp_path / "excel_parcer").mkdir()
    result = asyncio.run(
        run_command(
            [sys.executable, "-c", "import excel_parcer.excel_processing"],
            tmp_path,
            timeout=10,
        )
    )

    assert result.exit_code != 0
    assert result.error_class == "command_failed"


def test_run_command_keeps_missing_local_package_as_command_failure(tmp_path):
    (tmp_path / "excel_parcer").mkdir()
    result = asyncio.run(
        run_command(
            [sys.executable, "-c", "import excel_parcer.excel_processing"],
            tmp_path,
            timeout=10,
        )
    )

    assert result.exit_code != 0
    assert result.error_class == "command_failed"


def test_run_command_classifies_missing_executable_as_dependency_blocked(tmp_path):
    result = asyncio.run(run_command(["executable-that-is-not-installed"], tmp_path, timeout=10))

    assert result.exit_code == 127
    assert result.error_class == "dependency_blocked"
    assert result.summary == "required command dependency is unavailable"


def test_run_command_classifies_missing_python_module_as_dependency_blocked(tmp_path):
    result = asyncio.run(
        run_command(
            [sys.executable, "-c", "import module_that_is_not_installed"],
            tmp_path,
            timeout=10,
        )
    )

    assert result.exit_code != 0
    assert result.error_class == "dependency_blocked"
    assert result.summary == "required command dependency is unavailable"
    assert "No module named" in result.stderr
