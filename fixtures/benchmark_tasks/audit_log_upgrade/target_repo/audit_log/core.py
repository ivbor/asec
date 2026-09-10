from __future__ import annotations

import json
from pathlib import Path


def load_events(path: str | Path) -> list[dict]:
    target = Path(path)
    if not target.exists():
        return []
    return json.loads(target.read_text(encoding="utf-8"))


def append_event(path: str | Path, event: dict) -> dict:
    events = load_events(path)
    events.append(dict(event))
    Path(path).write_text(json.dumps(events), encoding="utf-8")
    return events[-1]
