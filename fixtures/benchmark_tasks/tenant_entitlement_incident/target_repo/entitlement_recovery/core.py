class Entitlements:
    def __init__(self, state=None): self.state = state or {"usage": [], "access": {}, "invoices": {}, "quarantine": [], "audit": []}
    def can_access(self, tenant, feature): return feature in self.state["access"].get(tenant, [])
    def invoice_total(self, tenant, month): return self.state["invoices"].get(f"{tenant}:{month}", 0)
