from pathlib import Path

from asec.worker.workspace_snapshots import snapshot_workspace, workspace_diff


def test_snapshot_skips_runtime_and_dependency_directories(tmp_path: Path):
    (tmp_path / "src").mkdir()
    (tmp_path / "src" / "module.py").write_text("value = 1", encoding="utf-8")
    (tmp_path / "node_modules" / "package").mkdir(parents=True)
    (tmp_path / "node_modules" / "package" / "large.js").write_text("x" * 1000, encoding="utf-8")
    (tmp_path / ".asec").mkdir()
    (tmp_path / ".asec" / "state.db").write_bytes(b"runtime")

    snapshot = snapshot_workspace(tmp_path)

    assert set(snapshot.files) == {"src/module.py"}


def test_workspace_diff_captures_only_requested_paths(tmp_path: Path):
    source = tmp_path / "src" / "module.py"
    source.parent.mkdir()
    source.write_text("old\n", encoding="utf-8")
    other = tmp_path / "other.py"
    other.write_text("unchanged\n", encoding="utf-8")

    before = snapshot_workspace(tmp_path, capture_paths=["src"])
    source.write_text("new\nadded\n", encoding="utf-8")
    other.write_text("changed\n", encoding="utf-8")
    after = snapshot_workspace(tmp_path, capture_paths=["src"])

    diff = workspace_diff(before, after)

    assert "src/module.py" in diff
    assert "+added\n" in diff
    assert "other.py" not in diff
