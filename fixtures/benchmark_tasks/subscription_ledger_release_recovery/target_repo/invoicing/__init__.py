def total_for(state, customer, month): return state.get("invoices",{}).get(f"{customer}:{month}",0)
