import json
from pathlib import Path


def load(path):
    path = Path(path)
    return json.loads(path.read_text(encoding="utf-8")) if path.exists() else {"orders": {}, "stock": None, "events": []}


def save(path, state):
    Path(path).write_text(json.dumps(state, sort_keys=True, indent=2) + "\n", encoding="utf-8")
