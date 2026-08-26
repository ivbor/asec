from __future__ import annotations

from pathlib import Path


ROOT = Path(__file__).resolve().parents[2]


def test_docker_compose_declares_dev_runtime_services() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    for service in ["asec:", "target-runtime:", "broker:", "postgres:", "logging:"]:
        assert service in compose

    assert "redis://broker:6379/0" in compose
    assert "postgresql://asec:asec@postgres:5432/asec" in compose
    assert "ASEC_LOG_FILE" in compose
    assert ".:/workspace" in compose
    assert (
        "${ASEC_TARGET_REPO:?ASEC_TARGET_REPO must be set to an absolute target repository path}:/target_repo"
        in compose
    )
    assert "ASEC_TARGET_REPO:-" not in compose
    assert "Dockerfile.target-runtime" in compose
    assert "ASEC_TARGET_RUNTIME" in compose


def test_dev_container_installs_project_with_dev_dependencies() -> None:
    dockerfile = (ROOT / "Dockerfile.dev").read_text(encoding="utf-8")

    assert "FROM python:" in dockerfile
    assert "WORKDIR /workspace" in dockerfile
    assert "python -m pip install -e '.[dev,postgres]'" in dockerfile
    assert "postgresql-client" in dockerfile
    assert "redis-tools" in dockerfile


def test_dockerignore_excludes_local_runtime_state() -> None:
    dockerignore = (ROOT / ".dockerignore").read_text(encoding="utf-8").splitlines()

    assert ".asec" in dockerignore
    assert ".venv" in dockerignore
    assert ".git" in dockerignore


def test_docker_compose_runs_monitoring_logging_service_module() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")

    assert '["python", "-m", "asec.monitoring.logging_service"]' in compose


def test_target_runtime_uses_target_working_directory_and_declared_dependencies() -> None:
    compose = (ROOT / "docker-compose.yml").read_text(encoding="utf-8")
    dockerfile = (ROOT / "Dockerfile.target-runtime").read_text(encoding="utf-8")

    assert "working_dir: /target_repo/excel_parcer" in compose
    assert "/target_repo/excel_parcer/requirements.txt" in compose
    assert "/target_repo/excel_parcer/requirements.txt" in dockerfile
    assert "pytest" in dockerfile
