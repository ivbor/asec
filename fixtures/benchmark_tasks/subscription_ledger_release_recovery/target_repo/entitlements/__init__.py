def enabled(state, customer, feature): return feature in state.get("entitlements",{}).get(customer,[])
