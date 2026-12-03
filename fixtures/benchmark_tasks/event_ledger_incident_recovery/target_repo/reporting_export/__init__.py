from ledger_recovery.projections import daily_projection
def daily_total(ledger, date):
    return daily_projection(ledger.state["events"]).get(date, 0)
