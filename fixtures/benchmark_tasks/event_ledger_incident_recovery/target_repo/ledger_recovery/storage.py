import json
from pathlib import Path

def load(path):
    path = Path(path)
    return json.loads(path.read_text()) if path.exists() else {"events": [], "balances": {}, "quarantine": [], "audit": []}

def save(path, state):
    Path(path).write_text(json.dumps(state, indent=2, sort_keys=True) + "\n")
