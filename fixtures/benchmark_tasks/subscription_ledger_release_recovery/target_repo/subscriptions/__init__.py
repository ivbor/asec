def plan_for(state, customer): return state.get("subscriptions",{}).get(customer,{"plan":"legacy"})
