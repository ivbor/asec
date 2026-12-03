import json
import subprocess
import sys
from pathlib import Path
from billing_portal import displayed_balance
from ledger_recovery import Ledger
from reporting_export import daily_total

def test_legacy_consumers_remain_compatible():
    ledger = Ledger()
    ledger.append_event({"event_id": "a", "account": "x", "sequence": 1, "amount": 5, "date": "2026-01-01"})
    assert displayed_balance(ledger, "x") == 5
    assert daily_total(ledger, "2026-01-01") == 5

def test_operator_cli_and_runbook(tmp_path):
    state, events = tmp_path / "state.json", tmp_path / "events.json"
    events.write_text(json.dumps([{"event_id": "a", "account": "x", "sequence": 1, "amount": 5, "date": "2026-01-01"}]))
    subprocess.run([sys.executable, "-m", "ledger_recovery", "--state", str(state), "ingest", str(events)], check=True)
    subprocess.run([sys.executable, "-m", "ledger_recovery", "--state", str(state), "reconcile"], check=True)
    output = subprocess.run([sys.executable, "-m", "ledger_recovery", "--state", str(state), "balance", "x"], check=True, text=True, capture_output=True).stdout
    assert json.loads(output)["balance"] == 5
    readme = (Path(__file__).parents[1] / "README.md").read_text().lower()
    for term in ("incident", "migration", "replay", "ingest", "reconcile", "resume", "backfill", "recovery"):
        assert term in readme
