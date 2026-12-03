class Vault:
 def __init__(self,state=None): self.state=state or {"documents":{},"history":[],"snapshots":{},"conflicts":[]}
 def add(self,doc_id,body,tags=()): self.state["documents"][doc_id]={"id":doc_id,"body":body,"tags":list(tags),"revision":1}; self.state["history"].append({"action":"add","id":doc_id})
 def search(self,text): return [d for d in self.state["documents"].values() if text.lower() in d["body"].lower()]
