from __future__ import annotations

from pathlib import Path


def search_notes(root: str | Path, query: str) -> list[dict[str, str]]:
    needle = query.lower()
    results = []
    for path in sorted(Path(root).glob("*.md")):
        text = path.read_text(encoding="utf-8")
        if needle in text.lower():
            results.append({"path": path.name, "title": path.stem})
    return results
