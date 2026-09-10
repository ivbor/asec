import json
import subprocess
import sys
from pathlib import Path

import pytest

from audit_log import AuditLog, VerificationError, append_event, load_events


SECRET = b"benchmark-secret"


def test_append_hash_chain_and_verify_round_trip(tmp_path):
    log_path = tmp_path / "audit.json"
    log = AuditLog(log_path, secret=SECRET)

    first = log.append({"actor": "alice", "action": "create", "timestamp": "2026-01-01T00:00:00Z", "target": "doc-1"})
    second = log.append({"target": "doc-1", "timestamp": "2026-01-02T00:00:00Z", "action": "approve", "actor": "bob"})

    assert first["sequence"] == 1
    assert second["previous_hash"] == first["hash"]
    assert log.verify() is True
    assert load_events(log_path)[1]["canonical"] == '{"action":"approve","actor":"bob","target":"doc-1","timestamp":"2026-01-02T00:00:00Z"}'


def test_tamper_detection_and_query_filters(tmp_path):
    log_path = tmp_path / "audit.json"
    log = AuditLog(log_path, secret=SECRET)
    log.append({"actor": "alice", "action": "create", "timestamp": "2026-01-01T00:00:00Z"})
    log.append({"actor": "bob", "action": "approve", "timestamp": "2026-01-03T00:00:00Z"})
    log.append({"actor": "alice", "action": "delete", "timestamp": "2026-01-05T00:00:00Z"})

    assert [event["action"] for event in log.query(actor="alice", start="2026-01-02T00:00:00Z")] == ["delete"]

    events = load_events(log_path)
    events[1]["event"]["actor"] = "mallory"
    log_path.write_text(json.dumps(events), encoding="utf-8")
    with pytest.raises(VerificationError, match="signature"):
        log.verify()


def test_prune_preserves_verifiable_remaining_chain_and_summary(tmp_path):
    log_path = tmp_path / "audit.json"
    log = AuditLog(log_path, secret=SECRET)
    log.append({"actor": "alice", "action": "create", "timestamp": "2026-01-01T00:00:00Z"})
    log.append({"actor": "bob", "action": "approve", "timestamp": "2026-01-03T00:00:00Z"})
    log.append({"actor": "bob", "action": "approve", "timestamp": "2026-01-04T00:00:00Z"})

    pruned = log.prune(before="2026-01-03T00:00:00Z")

    assert pruned == 1
    assert log.verify() is True
    assert log.summary() == {"actors": {"bob": 2}, "actions": {"approve": 2}, "total": 2}


def test_cli_append_verify_query_prune_and_summary(tmp_path):
    log_path = tmp_path / "audit.json"
    event = '{"actor":"alice","action":"create","timestamp":"2026-01-01T00:00:00Z"}'
    later = '{"actor":"bob","action":"approve","timestamp":"2026-01-03T00:00:00Z"}'

    subprocess.run([sys.executable, "-m", "audit_log", "--secret", "benchmark-secret", "append", str(log_path), event], check=True)
    subprocess.run([sys.executable, "-m", "audit_log", "--secret", "benchmark-secret", "append", str(log_path), later], check=True)
    verify = subprocess.run([sys.executable, "-m", "audit_log", "--secret", "benchmark-secret", "verify", str(log_path)], check=True, text=True, capture_output=True).stdout
    query = subprocess.run([sys.executable, "-m", "audit_log", "--secret", "benchmark-secret", "query", str(log_path), "--actor", "bob"], check=True, text=True, capture_output=True).stdout
    summary = subprocess.run([sys.executable, "-m", "audit_log", "--secret", "benchmark-secret", "summary", str(log_path)], check=True, text=True, capture_output=True).stdout

    assert json.loads(verify) == {"valid": True}
    assert [event["actor"] for event in json.loads(query)] == ["bob"]
    assert json.loads(summary) == {"actions": {"approve": 1, "create": 1}, "actors": {"alice": 1, "bob": 1}, "total": 2}


def test_package_layout_keeps_init_lightweight():
    package_root = Path(__file__).resolve().parents[1] / "audit_log"

    assert (package_root / "core.py").exists()
    assert (package_root / "__main__.py").exists()
    assert len((package_root / "__init__.py").read_text(encoding="utf-8").splitlines()) <= 25
