from __future__ import annotations

import asyncio
import contextlib
import json
import shlex
import shutil
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

from asec.runtime.config import Config
from asec.code_intelligence.adapters.base import ExtractedSymbol


class LspClient(Protocol):
    async def document_symbols(self, path: Path, *, repo_root: Path) -> object:
        ...


@dataclass(frozen=True)
class LspSymbolProvider:
    command: tuple[str, ...]
    timeout_seconds: float = 10.0
    client: LspClient | None = None
    name: str = "lsp"

    async def is_available(self) -> bool:
        if self.client is not None:
            return True
        return bool(self.command and shutil.which(self.command[0]))

    async def extract_symbols(self, path: Path, *, repo_root: Path) -> list[ExtractedSymbol]:
        client = self.client or StdioLspClient(command=self.command, timeout_seconds=self.timeout_seconds)
        payload = await client.document_symbols(path, repo_root=repo_root)
        return _symbols_from_lsp(payload)


@dataclass(frozen=True)
class StdioLspClient:
    command: tuple[str, ...]
    timeout_seconds: float = 10.0

    async def document_symbols(self, path: Path, *, repo_root: Path) -> object:
        process = await asyncio.create_subprocess_exec(
            *self.command,
            stdin=asyncio.subprocess.PIPE,
            stdout=asyncio.subprocess.PIPE,
            stderr=asyncio.subprocess.PIPE,
            cwd=repo_root,
        )
        try:
            root_uri = repo_root.resolve().as_uri()
            document_uri = path.resolve().as_uri()
            text = path.read_text(encoding="utf-8")
            await _send_message(
                process,
                {
                    "jsonrpc": "2.0",
                    "id": 1,
                    "method": "initialize",
                    "params": {
                        "processId": None,
                        "rootUri": root_uri,
                        "capabilities": {},
                    },
                },
            )
            await _read_response(process, 1, timeout=self.timeout_seconds)
            await _send_message(process, {"jsonrpc": "2.0", "method": "initialized", "params": {}})
            await _send_message(
                process,
                {
                    "jsonrpc": "2.0",
                    "method": "textDocument/didOpen",
                    "params": {
                        "textDocument": {
                            "uri": document_uri,
                            "languageId": _language_id(path),
                            "version": 1,
                            "text": text,
                        }
                    },
                },
            )
            await _send_message(
                process,
                {
                    "jsonrpc": "2.0",
                    "id": 2,
                    "method": "textDocument/documentSymbol",
                    "params": {"textDocument": {"uri": document_uri}},
                },
            )
            response = await _read_response(process, 2, timeout=self.timeout_seconds)
            await _send_message(process, {"jsonrpc": "2.0", "id": 3, "method": "shutdown", "params": None})
            await _read_response(process, 3, timeout=self.timeout_seconds)
            await _send_message(process, {"jsonrpc": "2.0", "method": "exit", "params": None})
            return response.get("result")
        finally:
            process.terminate()
            try:
                await asyncio.wait_for(process.wait(), timeout=1)
            except TimeoutError:
                process.kill()
                with contextlib.suppress(ProcessLookupError):
                    await process.wait()


def lsp_symbol_provider_from_config(config: Config) -> LspSymbolProvider | None:
    settings = config.section("lsp")
    if not bool(settings.get("enabled", False)):
        return None
    command = _command_from_settings(settings)
    timeout_seconds = settings.get("timeout_seconds", 10.0)
    if not isinstance(timeout_seconds, int | float):
        raise ValueError("lsp setting timeout_seconds must be a number")
    return LspSymbolProvider(command=command, timeout_seconds=float(timeout_seconds))


def _symbols_from_lsp(payload: object) -> list[ExtractedSymbol]:
    if payload is None:
        return []
    if not isinstance(payload, list):
        raise ValueError("LSP documentSymbol response must be a list")
    symbols: list[ExtractedSymbol] = []
    for item in payload:
        if isinstance(item, dict):
            symbols.extend(_symbol_from_lsp_item(item, parent_qualified_name=None))
    return symbols


def _symbol_from_lsp_item(item: dict[str, Any], *, parent_qualified_name: str | None) -> list[ExtractedSymbol]:
    name = _required_string(item.get("name"), "LSP symbol name")
    qualified_name = f"{parent_qualified_name}.{name}" if parent_qualified_name else name
    range_payload = _range_payload(item)
    symbol = ExtractedSymbol(
        symbol_type=_symbol_type(item.get("kind"), bool(parent_qualified_name)),
        name=name,
        qualified_name=qualified_name,
        signature=_optional_string(item.get("detail")) or name,
        line_start=_line(range_payload, "start"),
        line_end=_line(range_payload, "end"),
        visibility="private" if name.startswith("_") else "public",
        parent_qualified_name=parent_qualified_name,
    )
    symbols = [symbol]
    children = item.get("children")
    if isinstance(children, list):
        for child in children:
            if isinstance(child, dict):
                symbols.extend(_symbol_from_lsp_item(child, parent_qualified_name=qualified_name))
    return symbols


def _range_payload(item: dict[str, Any]) -> dict[str, Any] | None:
    if isinstance(item.get("range"), dict):
        return item["range"]
    location = item.get("location")
    if isinstance(location, dict) and isinstance(location.get("range"), dict):
        return location["range"]
    return None


def _symbol_type(kind: object, has_parent: bool) -> str:
    if kind == 5:
        return "class"
    if kind == 6:
        return "method"
    if kind == 12:
        return "method" if has_parent else "function"
    if kind == 13:
        return "variable"
    if kind == 14:
        return "constant"
    return "symbol"


def _line(range_payload: dict[str, Any] | None, key: str) -> int | None:
    if range_payload is None:
        return None
    position = range_payload.get(key)
    if isinstance(position, dict) and isinstance(position.get("line"), int):
        return position["line"] + 1
    return None


async def _send_message(process: asyncio.subprocess.Process, message: dict[str, Any]) -> None:
    if process.stdin is None:
        raise ValueError("LSP process stdin is not available")
    body = json.dumps(message, separators=(",", ":")).encode("utf-8")
    process.stdin.write(f"Content-Length: {len(body)}\r\n\r\n".encode("ascii") + body)
    await process.stdin.drain()


async def _read_response(process: asyncio.subprocess.Process, expected_id: int, *, timeout: float) -> dict[str, Any]:
    while True:
        payload = await asyncio.wait_for(_read_message(process), timeout=timeout)
        if payload.get("id") == expected_id:
            if "error" in payload:
                raise ValueError(f"LSP request {expected_id} failed: {payload['error']}")
            return payload


async def _read_message(process: asyncio.subprocess.Process) -> dict[str, Any]:
    if process.stdout is None:
        raise ValueError("LSP process stdout is not available")
    headers = b""
    while b"\r\n\r\n" not in headers:
        chunk = await process.stdout.read(1)
        if not chunk:
            raise ValueError("LSP process closed before sending a response")
        headers += chunk
    content_length = _content_length(headers.decode("ascii", errors="replace"))
    body = await process.stdout.read(content_length)
    if len(body) != content_length:
        raise ValueError("LSP process closed before sending full response")
    payload = json.loads(body.decode("utf-8"))
    if not isinstance(payload, dict):
        raise ValueError("LSP response must be a JSON object")
    return payload


def _content_length(headers: str) -> int:
    for line in headers.splitlines():
        name, _, value = line.partition(":")
        if name.lower() == "content-length":
            return int(value.strip())
    raise ValueError("LSP response missing Content-Length header")


def _command_from_settings(settings: dict[str, object]) -> tuple[str, ...]:
    command = settings.get("command")
    if isinstance(command, str):
        parts = tuple(shlex.split(command))
    elif isinstance(command, list) and all(isinstance(item, str) for item in command):
        parts = tuple(command)
    else:
        raise ValueError("lsp setting command must be a string or list of strings")
    if not parts:
        raise ValueError("lsp setting command must not be empty")
    return parts


def _language_id(path: Path) -> str:
    if path.suffix == ".py":
        return "python"
    return path.suffix.lstrip(".") or "plaintext"


def _required_string(value: object, label: str) -> str:
    if not isinstance(value, str) or not value:
        raise ValueError(f"{label} must be a non-empty string")
    return value


def _optional_string(value: object) -> str | None:
    return value if isinstance(value, str) and value else None
