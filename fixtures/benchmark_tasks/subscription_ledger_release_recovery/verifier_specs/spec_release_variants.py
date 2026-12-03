from subscriptions.recovery import ReleaseRecovery

def test_interleaved_duplicate_schemes_replay_once():
 state={"version":2,"subscriptions":{"c":{"plan":"pro","feature":"api"}},"usage":[{"id":"old","legacy_id":"x","customer":"c","month":"2026-01","amount":5},{"event_id":"new","legacy_id":"x","customer":"c","month":"2026-01","amount":5},{"event_id":"later","customer":"c","month":"2026-01","amount":3}],"checkpoint":{"offset":1},"invoices":{},"entitlements":{},"audit":[]}
 ReleaseRecovery(state).recover_release("r"); assert state["invoices"]["c:2026-01"]==8
def test_invoice_and_entitlement_projection_share_ledger():
 state={"version":1,"subscriptions":{"c":{"plan":"pro","feature":"api"}},"usage":[{"id":"x","customer":"c","month":"2026-01","amount":2}],"invoices":{},"entitlements":{},"audit":[]}
 ReleaseRecovery(state).recover_release("r"); assert state["invoices"]["c:2026-01"]==2 and state["entitlements"]["c"]==["api"]
def test_interrupted_recovery_resumes_and_rolls_back():
 state={"version":1,"subscriptions":{},"usage":[],"invoices":{},"entitlements":{},"audit":[],"recovery":{"r":{"phase":"replay"}}}; recovery=ReleaseRecovery(state); recovery.resume_recovery("r"); assert state["recovery"]["r"]["phase"]=="complete"; assert recovery.rollback_recovery("r")["phase"]=="rolled_back"
