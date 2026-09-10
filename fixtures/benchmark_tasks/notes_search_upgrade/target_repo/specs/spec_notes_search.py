import json
import subprocess
import sys

from notes_search import search_notes


def _note(root, name, text):
    path = root / name
    path.write_text(text, encoding="utf-8")


def test_search_ranks_title_before_body_and_returns_snippets(tmp_path):
    _note(tmp_path, "api.md", "---\ntags: backend, urgent\n---\nRetry timeout policy.")
    _note(tmp_path, "timeout.md", "---\ntags: ops\n---\nAPI retry notes.")

    results = search_notes(tmp_path, "timeout")

    assert [item["path"] for item in results] == ["timeout.md", "api.md"]
    assert "snippet" in results[0]
    assert "timeout" in results[0]["snippet"].lower()


def test_repeated_tag_filters_require_all_tags(tmp_path):
    _note(tmp_path, "a.md", "---\ntags: backend, urgent\n---\nRedis outage")
    _note(tmp_path, "b.md", "---\ntags: backend\n---\nRedis notes")

    assert [item["path"] for item in search_notes(tmp_path, "redis", tags=["backend", "urgent"])] == ["a.md"]


def test_cli_accepts_repeated_tag_filter(tmp_path):
    _note(tmp_path, "a.md", "---\ntags: backend, urgent\n---\nRedis outage")
    _note(tmp_path, "b.md", "---\ntags: backend\n---\nRedis notes")

    output = subprocess.run(
        [sys.executable, "-m", "notes_search", str(tmp_path), "redis", "--tag", "backend", "--tag", "urgent"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout

    assert [item["path"] for item in json.loads(output)] == ["a.md"]
