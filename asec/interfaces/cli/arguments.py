from __future__ import annotations

import argparse
import json
from typing import Any


def add_metadata_argument(parser: argparse.ArgumentParser) -> None:
    parser.add_argument("--metadata", default="{}")


def parse_optional_json(value: str | None) -> Any:
    if value is None:
        return None
    return json.loads(value)
