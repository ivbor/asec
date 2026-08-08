import pytest

from asec.control.ownership import is_owned_path, require_owned_path


def test_write_inside_owned_path_allowed(tmp_path):
    root = tmp_path
    (root / "asec").mkdir()
    assert is_owned_path(root, "asec/file.py", ["asec"])


def test_write_outside_owned_path_denied(tmp_path):
    root = tmp_path
    (root / "docs").mkdir()
    with pytest.raises(ValueError, match="owned_paths"):
        require_owned_path(root, "docs/file.md", ["asec"])


def test_path_traversal_denied(tmp_path):
    with pytest.raises(ValueError, match="outside project root"):
        require_owned_path(tmp_path, "../outside.txt", ["."])

