from __future__ import annotations

from pathlib import Path

from asec.runtime.config import Config
from asec.model_clients.base import ModelClient
from asec.model_clients.codex_cli import CodexCliClient
from asec.model_clients.dry_run import DryRunModelClient


def fixture_dir(config: Config, role: str) -> Path:
    return config.root / "tests" / "model_calls" / "fixtures" / role


def record_dir(config: Config, record_kind: str, role: str) -> Path:
    return config.root / "tests" / "model_calls" / "records" / record_kind / role


def run_record_dir(config: Config, record_kind: str, role: str, run_name: str) -> Path:
    path = record_dir(config, record_kind, role) / run_name
    path.mkdir(parents=True, exist_ok=True)
    return path


def default_run_record_kind(client: ModelClient) -> str:
    if isinstance(client, DryRunModelClient):
        return "dry_run"
    if isinstance(client, CodexCliClient):
        return "live"
    return "dry_run"
