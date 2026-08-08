from __future__ import annotations

import json
import subprocess
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from asec.runtime.config import Config
from asec.code_intelligence.adapters.base import ExtractedSymbol


class SymbolProvider(Protocol):
    name: str

    def is_available(self) -> bool:
        ...

    def extract_symbols(self, path: Path, *, repo_root: Path) -> list[ExtractedSymbol]:
        ...


@dataclass(frozen=True)
class CtagsSymbolProvider:
    command: str = "ctags"
    timeout_seconds: float = 10.0
    name: str = "ctags"

    def is_available(self) -> bool:
        try:
            result = subprocess.run(
                [self.command, "--version"],
                check=False,
                capture_output=True,
                text=True,
                timeout=self.timeout_seconds,
            )
        except (FileNotFoundError, subprocess.SubprocessError):
            return False
        return result.returncode == 0

    def extract_symbols(self, path: Path, *, repo_root: Path) -> list[ExtractedSymbol]:
        result = subprocess.run(
            [
                self.command,
                "--output-format=json",
                "--fields=+neK",
                "--extras=-F",
                "-f",
                "-",
                str(path),
            ],
            check=False,
            capture_output=True,
            text=True,
            timeout=self.timeout_seconds,
            cwd=repo_root,
        )
        if result.returncode != 0:
            raise ValueError(f"ctags failed for {path}: {result.stderr.strip()}")
        return [_symbol_from_tag(tag) for tag in _parse_json_lines(result.stdout)]


def symbol_provider_from_config(config: Config) -> SymbolProvider | None:
    settings = config.section("ctags")
    if not bool(settings.get("enabled", False)):
        return None
    command = settings.get("command", "ctags")
    if not isinstance(command, str) or not command.strip():
        raise ValueError("ctags setting command must be a non-empty string")
    timeout_seconds = settings.get("timeout_seconds", 10.0)
    if not isinstance(timeout_seconds, int | float):
        raise ValueError("ctags setting timeout_seconds must be a number")
    return CtagsSymbolProvider(command=command, timeout_seconds=float(timeout_seconds))


def _parse_json_lines(output: str) -> list[dict[str, Any]]:
    tags: list[dict[str, Any]] = []
    for line in output.splitlines():
        if not line.strip():
            continue
        payload = json.loads(line)
        if isinstance(payload, dict) and payload.get("_type", "tag") == "tag":
            tags.append(payload)
    return tags


def _symbol_from_tag(tag: dict[str, Any]) -> ExtractedSymbol:
    name = _string_value(tag.get("name"), "ctags tag name")
    scope = tag.get("scope")
    parent = str(scope) if scope is not None else None
    qualified_name = f"{parent}.{name}" if parent else name
    return ExtractedSymbol(
        symbol_type=_symbol_type(tag),
        name=name,
        qualified_name=qualified_name,
        signature=_optional_string(tag.get("signature")) or name,
        line_start=_optional_int(tag.get("line")),
        line_end=_optional_int(tag.get("end")),
        visibility="private" if name.startswith("_") else "public",
        parent_qualified_name=parent,
    )


def _symbol_type(tag: dict[str, Any]) -> str:
    kind = str(tag.get("kind", "")).lower()
    kind_name = str(tag.get("kindName", "")).lower()
    value = kind_name or kind
    if value in {"class", "c"}:
        return "class"
    if value in {"function", "func", "f"}:
        return "function"
    if value in {"method", "member", "m"}:
        return "method"
    if value in {"constant", "const", "macro", "d"}:
        return "constant"
    return value or "symbol"


def _string_value(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None


def _optional_int(value: object) -> int | None:
    if isinstance(value, int):
        return value
    if isinstance(value, str) and value.isdigit():
        return int(value)
    return None
