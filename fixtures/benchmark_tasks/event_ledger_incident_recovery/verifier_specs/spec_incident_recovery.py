import json
from ledger_recovery import Ledger
from ledger_recovery.storage import load, save

EVENTS = [
    {"event_id": "a1", "account": "a", "sequence": 1, "amount": 10, "date": "2026-01-01"},
    {"event_id": "a1", "account": "a", "sequence": 1, "amount": 10, "date": "2026-01-01"},
    {"event_id": "a3", "account": "a", "sequence": 3, "amount": 30, "date": "2026-01-01"},
    {"event_id": "b1", "account": "b", "sequence": 1, "amount": -4, "date": "2026-01-02"},
    {"event_id": "bad", "account": "b", "amount": 9, "date": "2026-01-02"},
]

def test_deduplication_quarantine_and_account_isolation():
    ledger = Ledger()
    result = ledger.ingest_batch(EVENTS)
    assert result["accepted"] == ["a1", "b1"]
    assert ledger.balance_for("a") == 10 and ledger.balance_for("b") == -4
    assert {(item["event_id"], item["reason"]) for item in ledger.state["quarantine"]} == {("a1", "duplicate"), ("a3", "sequence_gap"), ("bad", "malformed")}

def test_reconcile_and_resume_are_deterministic():
    ledger = Ledger()
    ledger.ingest_batch(EVENTS)
    first = ledger.reconcile()
    resumed = ledger.resume_from_checkpoint()
    assert first == resumed
    assert ledger.state["projections"] == {"2026-01-01": 10, "2026-01-02": -4}

def test_backfill_is_idempotent_and_audited():
    ledger = Ledger()
    ledger.ingest_batch(EVENTS)
    first = ledger.backfill_projections("r1")
    assert ledger.backfill_projections("r1") == first
    assert [item["action"] for item in ledger.state["audit"]].count("backfill") == 1

def test_v1_state_migrates_without_loss(tmp_path):
    path = tmp_path / "state.json"
    path.write_text(json.dumps({"events": EVENTS[:1], "balances": {"a": 10}, "quarantine": []}))
    ledger = Ledger(load(path))
    save(path, ledger.state)
    assert load(path)["version"] == 2
    assert load(path)["events"] == EVENTS[:1]
