from __future__ import annotations

import sqlite3
from pathlib import Path

import pytest

from asec.config import Config
from asec.db import connect, init_db


@pytest.fixture
def config(tmp_path: Path) -> Config:
    prompts = tmp_path / "prompts"
    prompts.mkdir()
    source_prompt = Path(__file__).resolve().parents[1] / "prompts" / "project_manager.md"
    (prompts / "project_manager.md").write_text(source_prompt.read_text(encoding="utf-8"), encoding="utf-8")
    return Config.from_root(tmp_path)


@pytest.fixture
def conn(config: Config) -> sqlite3.Connection:
    init_db(config)
    connection = connect(config)
    try:
        yield connection
    finally:
        connection.close()
