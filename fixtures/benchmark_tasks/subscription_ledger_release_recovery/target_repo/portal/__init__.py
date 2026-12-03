from entitlements import enabled
def can_use(state, customer, feature): return enabled(state,customer,feature)
