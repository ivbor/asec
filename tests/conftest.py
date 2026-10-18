from __future__ import annotations

import os
import sqlite3
from pathlib import Path

import pytest

from asec.runtime import config as config_module
from asec.runtime.config import Config
from asec.storage.db import connect, init_db
from tests.support.gate_markers import classify_test_item, relative_node_path


POSTGRES_TEST_DATABASE = "asec_test"


def pytest_addoption(parser: pytest.Parser) -> None:
    parser.addoption(
        "--asec-db-backend",
        choices=["sqlite", "postgres"],
        default=os.environ.get("ASEC_TEST_DB_BACKEND", "sqlite"),
        help="Database backend for tests. Postgres mode is only supported inside the dev container.",
    )


def pytest_configure(config: pytest.Config) -> None:
    if config.getoption("--asec-db-backend") == "postgres" and not _inside_container():
        pytest.exit("Postgres test mode must be run inside the dev container with docker compose exec asec ...")


def pytest_collection_modifyitems(config: pytest.Config, items: list[pytest.Item]) -> None:
    for item in items:
        path = _node_path(config, item)
        names = classify_test_item(
            path,
            item.name,
            postgres_backend=config.getoption("--asec-db-backend") == "postgres",
        )
        for name in sorted(names):
            item.add_marker(getattr(pytest.mark, name))


@pytest.fixture
def config(tmp_path: Path, monkeypatch: pytest.MonkeyPatch, request: pytest.FixtureRequest) -> Config:
    backend = request.config.getoption("--asec-db-backend")
    if backend == "postgres":
        monkeypatch.setenv("ASEC_DATABASE_BACKEND", "postgresql")
        monkeypatch.setenv("ASEC_POSTGRES_DATABASE", POSTGRES_TEST_DATABASE)
        _ensure_postgres_test_database()
    else:
        monkeypatch.setenv("ASEC_DATABASE_BACKEND", "sqlite")
    config_module.probe_postgres.cache_clear()
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    source_prompt = Path(__file__).resolve().parents[1] / "prompts" / "project_manager.md"
    (prompts / "project_manager.md").write_text(source_prompt.read_text(encoding="utf-8"), encoding="utf-8")
    return Config.from_root(tmp_path)


@pytest.fixture
def conn(config: Config) -> sqlite3.Connection:
    if config.database.active_backend == "postgresql":
        _reset_postgres_schema(config)
    init_db(config)
    connection = connect(config)
    try:
        yield connection
    finally:
        connection.close()


def _inside_container() -> bool:
    return Path("/.dockerenv").exists() or os.environ.get("ASEC_DEV_CONTAINER") == "1"


def _ensure_postgres_test_database() -> None:
    import psycopg
    from psycopg import sql

    admin_url = "postgresql://asec:asec@postgres:5432/asec"
    with psycopg.connect(admin_url, autocommit=True) as connection:
        exists = connection.execute(
            "SELECT 1 FROM pg_database WHERE datname = %s",
            (POSTGRES_TEST_DATABASE,),
        ).fetchone()
        if exists is None:
            connection.execute(sql.SQL("CREATE DATABASE {}").format(sql.Identifier(POSTGRES_TEST_DATABASE)))


def _reset_postgres_schema(config: Config) -> None:
    connection = connect(config)
    try:
        connection.execute("DROP SCHEMA IF EXISTS public CASCADE")
        connection.execute("CREATE SCHEMA public")
        connection.commit()
    finally:
        connection.close()


def _node_path(config: pytest.Config, item: pytest.Item) -> str:
    return relative_node_path(config.rootpath, item.path)
