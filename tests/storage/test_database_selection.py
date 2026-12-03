from __future__ import annotations

from pathlib import Path
from types import SimpleNamespace

from asec.runtime import config as config_module
from asec.runtime.config import Config, select_database
from asec.storage import db as db_module


def test_database_selection_falls_back_to_sqlite_by_default_when_postgres_is_unavailable(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("ASEC_DATABASE_BACKEND", raising=False)
    monkeypatch.setattr(config_module, "probe_postgres", lambda: False)

    selection = select_database(tmp_path / "state.db")

    assert selection.preferred_backend == "postgresql"
    assert selection.active_backend == "sqlite"
    assert selection.fallback_reason == "postgresql_unavailable"


def test_database_selection_falls_back_to_sqlite_by_default_when_postgres_driver_is_missing(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("ASEC_DATABASE_BACKEND", raising=False)
    monkeypatch.setattr(config_module, "probe_postgres", lambda: True)
    monkeypatch.setattr(config_module, "postgres_driver_available", lambda: False)

    selection = select_database(tmp_path / "state.db")

    assert selection.preferred_backend == "postgresql"
    assert selection.active_backend == "sqlite"
    assert selection.fallback_reason == "postgresql_driver_missing"


def test_database_selection_uses_postgres_when_probe_and_driver_are_available(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.delenv("ASEC_DATABASE_BACKEND", raising=False)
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

    config = Config.from_root(tmp_path, database_backend="sqlite")

    assert config.database.active_backend == "sqlite"
    assert config.database.sqlite_path == tmp_path / ".asec" / "state.db"


def test_config_uses_project_prompts_when_present(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config_module, "probe_postgres", lambda: False)
    prompts_dir = tmp_path / "prompts"
    prompts_dir.mkdir()

    config = Config.from_root(tmp_path, database_backend="sqlite")

    assert config.prompts_dir == prompts_dir


def test_config_falls_back_to_bundled_prompts_for_external_repo(monkeypatch, tmp_path: Path) -> None:
    monkeypatch.setattr(config_module, "probe_postgres", lambda: False)

    config = Config.from_root(tmp_path, database_backend="sqlite")

    assert config.prompts_dir.name == "prompts"
    assert config.prompts_dir != tmp_path / "prompts"
    assert (config.prompts_dir / "general_software_engineer.md").exists()


def test_sqlite_connection_uses_extended_busy_timeout(monkeypatch, tmp_path: Path) -> None:
    connect_calls: list[dict[str, object]] = []

    class FakeConnection:
        def __init__(self) -> None:
            self.row_factory = None
            self.statements: list[str] = []

        def execute(self, statement: str):
            self.statements.append(statement)

    fake_connection = FakeConnection()

    def fake_connect(path: Path, *, timeout: int):
        connect_calls.append({"path": path, "timeout": timeout})
        return fake_connection

    monkeypatch.setattr(db_module.sqlite3, "connect", fake_connect)
    config = SimpleNamespace(
        db_path=tmp_path / "state.db",
        database=SimpleNamespace(active_backend="sqlite"),
    )

    conn = db_module.connect(config)

    assert isinstance(conn, db_module.ResilientConnection)
    assert conn._connection is fake_connection
    assert connect_calls == [
        {"path": tmp_path / "state.db", "timeout": db_module.SQLITE_BUSY_TIMEOUT_SECONDS}
    ]
    assert f"PRAGMA busy_timeout = {db_module.SQLITE_BUSY_TIMEOUT_MS}" in fake_connection.statements
