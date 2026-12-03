import json
from pathlib import Path
def load(path):
 p=Path(path); return json.loads(p.read_text()) if p.exists() else {"subscriptions":{},"usage":[],"invoices":{},"entitlements":{},"audit":[]}
def save(path,state): Path(path).write_text(json.dumps(state,sort_keys=True,indent=2)+"\n")
