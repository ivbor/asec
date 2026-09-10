import json
import subprocess
import sys
from pathlib import Path

import pytest

from config_merge import merge_configs


def test_recursive_merge_and_multiple_overlays_do_not_mutate_inputs():
    base = {"service": {"host": "localhost", "port": 80}, "features": {"search": False}}
    first = {"service": {"host": "api.example.test"}}
    second = {"features": {"search": True}, "service": {"workers": 3}}

    result = merge_configs(base, first, second)

    assert result == {"features": {"search": True}, "service": {"host": "api.example.test", "port": 80, "workers": 3}}
    assert base["service"]["host"] == "localhost"
    assert "workers" not in first["service"]


def test_simple_dictionary_merge_remains_compatible():
    assert merge_configs({"a": 1, "b": 2}, {"b": 3}) == {"a": 1, "b": 3}


def test_non_object_inputs_raise_clear_errors():
    with pytest.raises(ValueError, match="object"):
        merge_configs({"a": 1}, ["not", "an", "object"])


def test_cli_applies_overlays_and_emits_sorted_json(tmp_path):
    base = tmp_path / "base.json"
    first = tmp_path / "first.json"
    second = tmp_path / "second.json"
    base.write_text(json.dumps({"service": {"host": "localhost", "port": 80}}), encoding="utf-8")
    first.write_text(json.dumps({"service": {"host": "api.example.test"}}), encoding="utf-8")
    second.write_text(json.dumps({"features": {"search": True}}), encoding="utf-8")

    output = subprocess.run(
        [
            sys.executable,
            "-m",
            "config_merge",
            str(base),
            str(first),
            str(second),
        ],
        check=True,
        text=True,
        capture_output=True,
    ).stdout

    assert output == '{\n  "features": {\n    "search": true\n  },\n  "service": {\n    "host": "api.example.test",\n    "port": 80\n  }\n}\n'


def test_package_layout_keeps_init_lightweight():
    package_root = Path(__file__).resolve().parents[1] / "config_merge"

    assert (package_root / "core.py").exists()
    assert (package_root / "__main__.py").exists()
    assert len((package_root / "__init__.py").read_text(encoding="utf-8").splitlines()) <= 20
