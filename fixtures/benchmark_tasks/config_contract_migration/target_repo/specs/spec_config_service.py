import json
import subprocess
import sys

from config_service import load_config
from sample_app import endpoint_for


def test_v1_loads_as_v2_and_legacy_consumer_remains_compatible(tmp_path):
    source = tmp_path / "v1.json"
    source.write_text(json.dumps({"endpoint": "https://api.test", "retries": 3, "flags": ["search", "beta"]}), encoding="utf-8")
    assert load_config(source) == {
        "version": 2,
        "service": {"url": "https://api.test", "timeout_seconds": 30},
        "policy": {"max_retries": 3},
        "features": {"beta": True, "search": True},
    }
    assert endpoint_for(source) == "https://api.test"


def test_cli_migrate_and_show(tmp_path):
    source, output = tmp_path / "v1.json", tmp_path / "v2.json"
    source.write_text(json.dumps({"endpoint": "https://api.test", "retries": 1, "flags": []}), encoding="utf-8")
    subprocess.run([sys.executable, "-m", "config_service", "migrate", str(source), str(output)], check=True)
    shown = subprocess.run([sys.executable, "-m", "config_service", "show", str(output)], check=True, text=True, capture_output=True)
    assert json.loads(shown.stdout)["version"] == 2
