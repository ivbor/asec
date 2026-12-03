import json
from pathlib import Path


class ConfigError(ValueError):
    pass


def load_config(path):
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ConfigError("configuration must be an object")
    if data.get("version", 1) != 1:
        raise ConfigError("unsupported configuration version")
    return data


def load_legacy_endpoint(path):
    return load_config(path)["endpoint"]


def save_config(path, config):
    Path(path).write_text(json.dumps(config, indent=2, sort_keys=True) + "\n", encoding="utf-8")
