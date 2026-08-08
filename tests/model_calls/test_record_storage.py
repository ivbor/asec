from __future__ import annotations

import json

from asec.runtime.config import Config
from tests.model_calls.record_storage import write_model_call_record


def test_dry_run_record_preserves_inline_stderr(tmp_path):
    config = Config.from_root(tmp_path)
    path = tmp_path / "tests" / "model_calls" / "records" / "dry_run" / "pm" / "run" / "fixture.json"
    record = {"fixture_id": "fixture", "stderr": "dry-run debug", "output": "{}"}

    write_model_call_record(config, path, record)

    assert json.loads(path.read_text(encoding="utf-8")) == record


def test_live_record_moves_stderr_to_ignored_transcript_artifact(tmp_path):
    config = Config.from_root(tmp_path)
    path = tmp_path / "tests" / "model_calls" / "records" / "live" / "pm" / "run" / "fixture.json"
    record = {
        "fixture_id": "fixture",
        "model_invocation_id": "invocation-1",
        "stderr": "verbose subprocess transcript",
        "output": '{"decision": "accept"}',
    }

    write_model_call_record(config, path, record)

    compact = json.loads(path.read_text(encoding="utf-8"))
    assert compact == {
        "fixture_id": "fixture",
        "model_invocation_id": "invocation-1",
        "output": '{"decision": "accept"}',
        "transcript_ref": ".asec/artifacts/live-model-transcripts/pm/run/fixture.json",
    }

    transcript_path = tmp_path / compact["transcript_ref"]
    transcript = json.loads(transcript_path.read_text(encoding="utf-8"))
    assert transcript["source_record"] == "tests/model_calls/records/live/pm/run/fixture.json"
    assert transcript["stderr"] == "verbose subprocess transcript"
    assert transcript["record"] == record


def test_live_record_without_stderr_stays_compact_without_artifact(tmp_path):
    config = Config.from_root(tmp_path)
    path = tmp_path / "tests" / "model_calls" / "records" / "live" / "pm" / "run" / "fixture.json"
    record = {"fixture_id": "fixture", "stderr": "", "output": "{}"}

    write_model_call_record(config, path, record)

    compact = json.loads(path.read_text(encoding="utf-8"))
    assert compact == {"fixture_id": "fixture", "output": "{}"}
    assert not (tmp_path / ".asec" / "artifacts" / "live-model-transcripts").exists()
