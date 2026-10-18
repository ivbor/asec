from __future__ import annotations

import asyncio
import json
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from asec.runtime.config import Config
from asec.code_intelligence.adapters.base import ExtractedSymbol


class SymbolProvider(Protocol):
    name: str

    async def is_available(self) -> bool:
        ...

    async def extract_symbols(self, path: Path, *, repo_root: Path) -> list[ExtractedSymbol]:
        ...


@dataclass(frozen=True)
class CtagsSymbolProvider:
    command: str = "ctags"
    timeout_seconds: float = 10.0
    name: str = "ctags"

    async def is_available(self) -> bool:
        try:
            result = await _run_command([self.command, "--version"], timeout=self.timeout_seconds)
        except (FileNotFoundError, TimeoutError):
            return False
        return result.returncode == 0

    async def extract_symbols(self, path: Path, *, repo_root: Path) -> list[ExtractedSymbol]:
        result = await _run_command(
            [
                self.command,
                "--output-format=json",
                "--fields=+neK",
                "--extras=-F",
                "-f",
                "-",
                str(path),
            ],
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


@dataclass(frozen=True)
class _CompletedCommand:
    returncode: int
    stdout: str
    stderr: str


async def _run_command(command: list[str], *, timeout: float, cwd: Path | None = None) -> _CompletedCommand:
    process = await asyncio.create_subprocess_exec(
        *command,
        cwd=cwd,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
    )
    try:
        stdout, stderr = await asyncio.wait_for(process.communicate(), timeout=timeout)
    except TimeoutError:
        process.kill()
        await process.wait()
        raise
    return _CompletedCommand(
        returncode=process.returncode or 0,
        stdout=stdout.decode("utf-8", errors="replace") if stdout else "",
        stderr=stderr.decode("utf-8", errors="replace") if stderr else "",
    )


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
