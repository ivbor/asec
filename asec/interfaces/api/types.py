from __future__ import annotations

import json
from dataclasses import dataclass
from typing import Any


@dataclass(frozen=True)
class ApiRequest:
    method: str
    target: str
    body: bytes = b""


@dataclass(frozen=True)
class ApiResponse:
    status: int
    body: dict[str, Any]

    def to_json_bytes(self) -> bytes:
        return json.dumps(self.body, indent=2, sort_keys=True).encode("utf-8")
