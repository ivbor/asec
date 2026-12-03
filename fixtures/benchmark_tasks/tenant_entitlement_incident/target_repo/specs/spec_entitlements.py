import json, subprocess, sys
from pathlib import Path
from entitlement_recovery import Entitlements
from billing_consumer import monthly_invoice
from access_gateway import allowed
def test_legacy_consumers_remain_compatible():
 s=Entitlements({"usage":[],"access":{"t":["api"]},"invoices":{"t:2026-01":7},"quarantine":[],"audit":[]}); assert allowed(s,"t","api") and monthly_invoice(s,"t","2026-01")==7
def test_recovery_public_contract_shapes():
 s=Entitlements(); event={"event_id":"e1","tenant":"t","sequence":1,"feature":"api","amount":7,"month":"2026-01"}
 assert s.ingest_usage([event,event]) == {"accepted":["e1"],"duplicates":["e1"],"quarantined":[]}
 s.reconcile_tenant("t"); assert s.resume_from_checkpoint()["t"] == s.reconcile_tenant("t")
 assert s.backfill_invoices("r1") == s.backfill_invoices("r1")
def test_sequence_gaps_quarantine_during_ingestion():
 s=Entitlements(); events=[{"event_id":"e1","tenant":"t","sequence":1,"feature":"api","amount":5,"month":"2026-01"},{"event_id":"e3","tenant":"t","sequence":3,"feature":"api","amount":9,"month":"2026-01"}]
 result=s.ingest_usage(events)
 assert result["accepted"] == ["e1"] and result["quarantined"] == ["e3"]
 assert s.invoice_total("t","2026-01") == 0
def test_cli_and_runbook(tmp_path):
 state,events=tmp_path/"s.json",tmp_path/"e.json"; events.write_text(json.dumps([{"event_id":"e1","tenant":"t","sequence":1,"feature":"api","amount":7,"month":"2026-01"}]))
 subprocess.run([sys.executable,"-m","entitlement_recovery","--state",str(state),"ingest",str(events)],check=True); subprocess.run([sys.executable,"-m","entitlement_recovery","--state",str(state),"reconcile","t"],check=True)
 assert json.loads(subprocess.run([sys.executable,"-m","entitlement_recovery","--state",str(state),"access","t","api"],check=True,text=True,capture_output=True).stdout)["allowed"]
 text=(Path(__file__).parents[1]/"README.md").read_text().lower(); assert all(x in text for x in ("migration","replay","tenant","rollback","recovery","ingest","reconcile","resume","backfill"))
