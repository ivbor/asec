class Ledger:
    def __init__(self, state=None):
        self.state = state or {"events": [], "balances": {}, "quarantine": [], "audit": []}

    def append_event(self, event):
        self.state["events"].append(event)
        account = event["account"]
        self.state["balances"][account] = self.state["balances"].get(account, 0) + event["amount"]

    def balance_for(self, account):
        return self.state["balances"].get(account, 0)
