import json
from pathlib import Path

import pytest

from config_service import ConfigError, load_config, save_config


def test_v2_validation_and_unknown_versions(tmp_path):
    bad = tmp_path / "bad.json"
    bad.write_text(json.dumps({"version": 3}), encoding="utf-8")
    with pytest.raises(ConfigError, match="version"):
        load_config(bad)
    bad.write_text(
        json.dumps({"version": 2, "service": {"url": "x"}, "policy": {"max_retries": 1}, "features": {}}),
        encoding="utf-8",
    )
    with pytest.raises(ConfigError, match="timeout"):
        load_config(bad)


def test_save_and_migrate_are_canonical(tmp_path):
    path = tmp_path / "config.json"
    config = {"policy": {"max_retries": 2}, "features": {"z": False, "a": True}, "version": 2, "service": {"timeout_seconds": 9, "url": "x"}}
    save_config(path, config)
    assert path.read_text(encoding="utf-8") == json.dumps(config, indent=2, sort_keys=True) + "\n"
    assert load_config(path) == config


def test_readme_documents_contract_migration():
    readme = (Path(__file__).parents[1] / "README.md").read_text(encoding="utf-8").lower()
    for term in ("v1", "v2", "endpoint", "service.url", "migrate", "show"):
        assert term in readme
