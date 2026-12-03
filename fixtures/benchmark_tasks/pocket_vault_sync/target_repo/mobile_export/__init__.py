def payload(vault): return sorted(vault.state["documents"].values(),key=lambda x:x["id"])
