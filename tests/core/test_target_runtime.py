from pathlib import Path

from asec.runtime.target_runtime import select_target_runtime


def test_target_runtime_prefers_target_virtualenv(tmp_path: Path, monkeypatch) -> None:
    executable = tmp_path / ".venv/bin/python"
    executable.parent.mkdir(parents=True)
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    monkeypatch.delenv("ASEC_TARGET_PYTHON", raising=False)
    monkeypatch.delenv("ASEC_TARGET_RUNTIME", raising=False)

    runtime = select_target_runtime(tmp_path)

    assert runtime.kind == "python"
    assert runtime.executable == executable
    assert runtime.source == ".venv/bin/python"


def test_target_runtime_prefers_shared_container_provisioned_virtualenv(tmp_path: Path, monkeypatch) -> None:
    executable = tmp_path / ".asec/runtime/.venv/bin/python"
    executable.parent.mkdir(parents=True)
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    monkeypatch.delenv("ASEC_TARGET_PYTHON", raising=False)
    monkeypatch.delenv("ASEC_TARGET_RUNTIME", raising=False)

    runtime = select_target_runtime(tmp_path)

    assert runtime.kind == "python"
    assert runtime.executable == executable
    assert runtime.source == ".asec/runtime/.venv/bin/python"


def test_target_runtime_finds_parent_repo_runtime_for_nested_package(tmp_path: Path, monkeypatch) -> None:
    package_root = tmp_path / "excel_parcer"
    package_root.mkdir()
    executable = tmp_path / ".asec" / "runtime" / ".venv" / "bin" / "python"
    executable.parent.mkdir(parents=True)
    executable.write_text("#!/bin/sh\n")
    executable.chmod(0o755)
    monkeypatch.delenv("ASEC_TARGET_PYTHON", raising=False)
    monkeypatch.delenv("ASEC_TARGET_RUNTIME", raising=False)

    runtime = select_target_runtime(package_root)

    assert runtime.available
    assert runtime.executable == executable
    assert runtime.working_directory == package_root


def test_target_runtime_exposes_nested_package_path(tmp_path: Path, monkeypatch) -> None:
    executable = tmp_path / ".asec/runtime/.venv/bin/python"
    executable.parent.mkdir(parents=True)
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    (tmp_path / "excel_parcer/excel_parcer").mkdir(parents=True)
    monkeypatch.delenv("ASEC_TARGET_PYTHON", raising=False)
    monkeypatch.delenv("ASEC_TARGET_RUNTIME", raising=False)

    runtime = select_target_runtime(tmp_path)

    assert runtime.environment == {"PYTHONPATH": str(tmp_path / "excel_parcer")}


def test_target_runtime_overrides_local_service_hosts_inside_container(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ASEC_TARGET_RUNTIME_NETWORK_HOST", "host.docker.internal")
    monkeypatch.setenv("ASEC_TARGET_RUNTIME_POSTGRES_PORT", "15432")
    monkeypatch.delenv("ASEC_TARGET_PYTHON", raising=False)
    monkeypatch.delenv("ASEC_TARGET_RUNTIME", raising=False)

    runtime = select_target_runtime(tmp_path)

    assert runtime.environment == {
        "POSTGRES_HOST": "host.docker.internal",
        "DATABASE_HOST": "host.docker.internal",
        "DB_HOST": "host.docker.internal",
        "REDIS_HOST": "host.docker.internal",
        "POSTGRES_PORT": "15432",
    }


def test_target_runtime_accepts_explicit_container_mode(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("ASEC_TARGET_PYTHON", raising=False)
    monkeypatch.setenv("ASEC_TARGET_RUNTIME", "1")

    runtime = select_target_runtime(tmp_path)

    assert runtime.kind == "container"
    assert runtime.executable is None
    assert runtime.available is True


def test_target_runtime_accepts_configured_interpreter(tmp_path: Path, monkeypatch) -> None:
    executable = tmp_path / "runtime/bin/python"
    executable.parent.mkdir(parents=True)
    executable.write_text("", encoding="utf-8")
    executable.chmod(0o755)
    monkeypatch.setenv("ASEC_TARGET_PYTHON", "runtime/bin/python")
    monkeypatch.delenv("ASEC_TARGET_RUNTIME", raising=False)

    runtime = select_target_runtime(tmp_path)

    assert runtime.kind == "python"
    assert runtime.executable == executable
    assert runtime.source == "configured"


def test_target_runtime_rejects_missing_configured_interpreter(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.setenv("ASEC_TARGET_PYTHON", "runtime/bin/python")
    monkeypatch.delenv("ASEC_TARGET_RUNTIME", raising=False)

    runtime = select_target_runtime(tmp_path)

    assert runtime.kind == "unavailable"
    assert runtime.source == "configured interpreter does not exist"


def test_target_runtime_blocks_when_no_runtime_is_provisioned(tmp_path: Path, monkeypatch) -> None:
    monkeypatch.delenv("ASEC_TARGET_PYTHON", raising=False)
    monkeypatch.delenv("ASEC_TARGET_RUNTIME", raising=False)

    runtime = select_target_runtime(tmp_path)

    assert runtime.kind == "unavailable"
    assert runtime.available is False
