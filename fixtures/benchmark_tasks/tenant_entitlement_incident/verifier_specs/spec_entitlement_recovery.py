from entitlement_recovery import Entitlements
from entitlement_recovery.storage import load, save
import json

EVENTS=[{"event_id":"a1","tenant":"a","sequence":1,"feature":"api","amount":5,"month":"2026-01"},{"event_id":"a1","tenant":"a","sequence":1,"feature":"api","amount":5,"month":"2026-01"},{"event_id":"a3","tenant":"a","sequence":3,"feature":"api","amount":9,"month":"2026-01"},{"event_id":"b1","tenant":"b","sequence":1,"feature":"reports","amount":4,"month":"2026-01"},{"event_id":"bad","tenant":"b","amount":1,"month":"2026-01"}]
def test_usage_quarantine_and_tenant_isolation():
 s=Entitlements(); assert s.ingest_usage(EVENTS)["accepted"]==["a1","b1"]; s.reconcile_tenant("a"); s.reconcile_tenant("b"); assert s.can_access("a","api") and s.can_access("b","reports"); assert len(s.state["quarantine"])==3
def test_reconcile_checkpoint_and_quota():
 s=Entitlements(); s.ingest_usage(EVENTS); first=s.reconcile_tenant("a"); assert s.resume_from_checkpoint()["a"]==first; assert s.invoice_total("a","2026-01")==5
def test_backfill_is_idempotent_and_audited():
 s=Entitlements(); s.ingest_usage(EVENTS); first=s.backfill_invoices("r1"); assert s.backfill_invoices("r1")==first; assert [x["action"] for x in s.state["audit"]].count("backfill")==1
def test_v1_migration_preserves_data(tmp_path):
 p=tmp_path/"s.json"; p.write_text(json.dumps({"usage":EVENTS[:1],"access":{},"invoices":{}})); s=Entitlements(load(p)); s.migrate_state(); save(p,s.state); assert load(p)["version"]==2 and load(p)["usage"]==EVENTS[:1]
