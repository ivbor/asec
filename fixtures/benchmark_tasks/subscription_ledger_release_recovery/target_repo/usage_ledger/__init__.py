def usage_for(state, customer): return [x for x in state.get("usage",[]) if x.get("customer")==customer]
