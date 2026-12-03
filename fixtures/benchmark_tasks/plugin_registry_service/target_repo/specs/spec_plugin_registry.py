import json
import subprocess
import sys
from pathlib import Path

import pytest

from plugin_registry import PluginRegistry


def test_manifest_validation_and_publish():
    registry = PluginRegistry()
    with pytest.raises(ValueError, match="manifest"):
        registry.publish({"name": "auth"})


def test_publish_resolve_and_dependency_checks():
    registry = PluginRegistry()
    registry.publish({"name": "auth", "version": "1.0.0", "capabilities": ["login"], "dependencies": []})
    registry.publish({"name": "auth", "version": "1.2.0", "capabilities": ["login"], "dependencies": []})
    registry.publish({"name": "billing", "version": "2.0.0", "capabilities": ["charge"], "dependencies": [{"name": "auth", "constraint": ">=1.1.0"}]})

    assert registry.resolve("auth", ">=1.0.0")["version"] == "1.2.0"
    assert registry.resolve("billing", ">=2.0.0")["dependencies_satisfied"] is True


def test_dependency_failure_is_explicit():
    registry = PluginRegistry()
    registry.publish({"name": "billing", "version": "2.0.0", "capabilities": [], "dependencies": [{"name": "auth", "constraint": ">=1.1.0"}]})

    with pytest.raises(ValueError, match="missing dependency"):
        registry.resolve("billing", ">=2.0.0", require_dependencies=True)


def test_enable_disable_audit_and_json_roundtrip(tmp_path):
    registry = PluginRegistry()
    registry.publish({"name": "auth", "version": "1.0.0", "capabilities": [], "dependencies": []})
    registry.enable("auth", "1.0.0", actor="ops")
    registry.disable("auth", "1.0.0", actor="ops")
    exported = registry.export_state()

    clone = PluginRegistry.import_state(exported)
    assert clone.resolve("auth", ">=1.0.0")["enabled"] is False
    assert [entry["action"] for entry in clone.audit_log] == ["publish", "enable", "disable"]


def test_cli_publish_resolve_enable_disable_export_and_readme(tmp_path):
    store = tmp_path / "registry.json"
    manifest = tmp_path / "auth.json"
    manifest.write_text(json.dumps({"name": "auth", "version": "1.0.0", "capabilities": ["login"], "dependencies": []}), encoding="utf-8")

    subprocess.run([sys.executable, "-m", "plugin_registry", "--store", str(store), "publish", str(manifest)], check=True)
    output = subprocess.run(
        [sys.executable, "-m", "plugin_registry", "--store", str(store), "resolve", "auth", ">=1.0.0"],
        check=True,
        text=True,
        capture_output=True,
    ).stdout

    assert json.loads(output)["version"] == "1.0.0"
    subprocess.run([sys.executable, "-m", "plugin_registry", "--store", str(store), "enable", "auth", "1.0.0"], check=True)
    subprocess.run([sys.executable, "-m", "plugin_registry", "--store", str(store), "disable", "auth", "1.0.0"], check=True)
    exported = subprocess.run(
        [sys.executable, "-m", "plugin_registry", "--store", str(store), "export"],
        check=True, text=True, capture_output=True,
    ).stdout
    assert json.loads(exported)["audit_log"][-1]["action"] == "disable"
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8").lower()
    for term in ("manifest", "publish", "resolve", "enable", "disable", "export"):
        assert term in readme
