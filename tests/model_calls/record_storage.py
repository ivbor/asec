from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from asec.runtime.config import Config


LIVE_RECORD_PARTS = ("tests", "model_calls", "records", "live")
TRANSCRIPT_ROOT = Path(".asec") / "artifacts" / "live-model-transcripts"


def write_model_call_record(config: Config, path: Path, record: dict[str, Any]) -> None:
    """Write a model-call record, compacting live process transcripts into ignored artifacts."""
    path = _absolute_path(config, path)
    path.parent.mkdir(parents=True, exist_ok=True)
    if not _is_live_record_path(config, path):
        _write_json(path, record)
        return

    compact_record = dict(record)
    stderr = compact_record.pop("stderr", "")
    if stderr:
        transcript_path = _transcript_path(config, path)
        transcript_path.parent.mkdir(parents=True, exist_ok=True)
        _write_json(
            transcript_path,
            {
                "source_record": str(path.relative_to(config.root)),
                "stderr": stderr,
                "record": record,
            },
        )
        compact_record["transcript_ref"] = str(transcript_path.relative_to(config.root))

    _write_json(path, compact_record)


def _is_live_record_path(config: Config, path: Path) -> bool:
    try:
        relative_parts = path.relative_to(config.root.resolve()).parts
    except ValueError:
        return False
    return relative_parts[: len(LIVE_RECORD_PARTS)] == LIVE_RECORD_PARTS


def _transcript_path(config: Config, record_path: Path) -> Path:
    root = config.root.resolve()
    relative_record = record_path.relative_to(root / Path(*LIVE_RECORD_PARTS))
    return root / TRANSCRIPT_ROOT / relative_record


def _absolute_path(config: Config, path: Path) -> Path:
    if path.is_absolute():
        return path
    return config.root.resolve() / path


def _write_json(path: Path, payload: dict[str, Any]) -> None:
    path.write_text(json.dumps(payload, indent=2, sort_keys=True), encoding="utf-8")
