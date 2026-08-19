from __future__ import annotations

from pathlib import Path

from asec.runtime import config as config_module
from asec.runtime.config import Config, select_database


def test_database_selection_falls_back_to_sqlite_when_postgres_is_unavailable(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config_module, "probe_postgres", lambda: False)

    selection = select_database(tmp_path / "state.db")

    assert selection.preferred_backend == "postgresql"
    assert selection.active_backend == "sqlite"
    assert selection.postgres_available is False
    assert selection.fallback_reason == "postgresql_unavailable"


def test_database_selection_reports_postgres_probe_without_claiming_adapter(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config_module, "probe_postgres", lambda: True)
    monkeypatch.setattr(config_module, "postgres_driver_available", lambda: False)

    selection = select_database(tmp_path / "state.db")

    assert selection.preferred_backend == "postgresql"
    assert selection.active_backend == "sqlite"
    assert selection.postgres_available is True
    assert selection.fallback_reason == "postgresql_driver_missing"


def test_database_selection_uses_postgres_when_probe_and_driver_are_available(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config_module, "probe_postgres", lambda: True)
    monkeypatch.setattr(config_module, "postgres_driver_available", lambda: True)

    selection = select_database(tmp_path / "state.db")

    assert selection.preferred_backend == "postgresql"
    assert selection.active_backend == "postgresql"
    assert selection.postgres_available is True
    assert selection.fallback_reason is None


def test_database_selection_can_be_forced_to_sqlite(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ASEC_DATABASE_BACKEND", "sqlite")
    monkeypatch.setattr(config_module, "probe_postgres", lambda: True)
    monkeypatch.setattr(config_module, "postgres_driver_available", lambda: True)

    selection = select_database(tmp_path / "state.db")

    assert selection.preferred_backend == "sqlite"
    assert selection.active_backend == "sqlite"
    assert selection.fallback_reason is None


def test_database_selection_forced_postgres_refuses_unavailable_backend(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setenv("ASEC_DATABASE_BACKEND", "postgresql")
    monkeypatch.setattr(config_module, "probe_postgres", lambda: False)

    try:
        select_database(tmp_path / "state.db")
    except RuntimeError as exc:
        assert "postgres is unavailable" in str(exc)
    else:
        raise AssertionError("forced postgres should fail when postgres is unavailable")


def test_config_includes_database_selection(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config_module, "probe_postgres", lambda: False)

    config = Config.from_root(tmp_path)

    assert config.database.active_backend == "sqlite"
    assert config.database.sqlite_path == tmp_path / ".asec" / "state.db"


def test_config_uses_project_prompts_when_present(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config_module, "probe_postgres", lambda: False)
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()

    config = Config.from_root(tmp_path)

    assert config.prompts_dir == prompts_dir


def test_config_falls_back_to_bundled_prompts_for_external_repo(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config_module, "probe_postgres", lambda: False)

    config = Config.from_root(tmp_path)

    assert config.prompts_dir.name == "prompts"
    assert config.prompts_dir != tmp_path / "prompts"
    assert (config.prompts_dir / "general_software_engineer.md").exists()
