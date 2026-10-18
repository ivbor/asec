from __future__ import annotations

import json
import subprocess
import sys

import pytest

from profile_store.core import normalize_profile


def test_normalize_profile_trims_and_deduplicates_tags():
    assert normalize_profile(" Ada ", [" Docs ", "docs", "API"]) == {
        "name": "Ada",
        "tags": ["docs", "api"],
    }


def test_normalize_profile_rejects_empty_name():
    with pytest.raises(ValueError):
        normalize_profile("  ", [])


def test_cli_uses_library_contract():
    completed = subprocess.run(
        [sys.executable, "-m", "profile_store", "--name", " Ada ", "--tag", "Docs", "--tag", "docs"],
        text=True,
        capture_output=True,
        check=False,
    )
    assert completed.returncode == 0, completed.stderr
    assert json.loads(completed.stdout) == {"name": "Ada", "tags": ["docs"]}
