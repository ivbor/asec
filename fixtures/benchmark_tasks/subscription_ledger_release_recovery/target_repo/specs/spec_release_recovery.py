import json, subprocess, sys
from pathlib import Path
from subscriptions.recovery import ReleaseRecovery
from partner_sdk import legacy_invoice
from portal import can_use
from monthly_export import row

def sample_state(): return {"version":1,"subscriptions":{"c":{"plan":"pro","feature":"api"}},"usage":[{"id":"old-1","customer":"c","month":"2026-01","amount":5}],"invoices":{"c:2026-01":5},"entitlements":{"c":["api"]},"audit":[]}
def test_legacy_consumers_remain_compatible():
 state=sample_state(); assert legacy_invoice(state,"c","2026-01")==5 and can_use(state,"c","api") and row(state,"c","2026-01")["total"]==5
def test_public_recovery_contract():
 state=sample_state(); recovery=ReleaseRecovery(state); result=recovery.recover_release("r1")
 assert result["run_id"]=="r1" and state["version"]==3 and recovery.resume_recovery("r1")==result
 assert recovery.export_audit("r1")[-1]["phase"]=="complete"
def test_cli_and_runbook_contract(tmp_path):
 state=tmp_path/"state.json"; state.write_text(json.dumps(sample_state()))
 subprocess.run([sys.executable,"-m","operator_cli","--state",str(state),"recover","r1"],check=True)
 out=subprocess.run([sys.executable,"-m","operator_cli","--state",str(state),"export-audit","r1"],check=True,text=True,capture_output=True).stdout
 assert json.loads(out)[-1]["phase"]=="complete"
 text=(Path(__file__).parents[1]/"README.md").read_text().lower(); assert all(x in text for x in ("migration","replay","rollback","resume","recover","export-audit"))
