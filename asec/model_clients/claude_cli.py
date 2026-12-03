"""Anthropic Claude CLI adapter implementing the provider-neutral model port."""

from __future__ import annotations

import asyncio
import json
import shutil
import time
from dataclasses import dataclass
from pathlib import Path

from .base import ModelRequest, ModelResponse


@dataclass
class ClaudeCliClient:
    executable: str = "claude"
    model: str | None = None
    timeout_seconds: int | float = 300

    async def complete(self, request: ModelRequest) -> ModelResponse:
        timeout = float(self.timeout_seconds)
        if timeout <= 0:
            raise ValueError("Claude response timeout must be positive")
        model = request.model or self.model
        command = [_resolve(self.executable), "--print", "--output-format", "text"]
        if model:
            command.extend(["--model", model])
        prompt = _prompt(request, timeout)
        started = time.perf_counter()
        try:
            process = await asyncio.create_subprocess_exec(
                *command,
                stdin=asyncio.subprocess.PIPE,
                stdout=asyncio.subprocess.PIPE,
                stderr=asyncio.subprocess.PIPE,
                cwd=str(Path(request.working_directory or ".").resolve()),
            )
            stdout, stderr = await asyncio.wait_for(process.communicate(prompt.encode()), timeout=timeout)
            return ModelResponse(stdout.decode(errors="replace"), process.returncode or 0, stderr.decode(errors="replace"), model or "claude-cli", duration_ms=round((time.perf_counter()-started)*1000))
        except TimeoutError:
            return ModelResponse("", 124, f"Claude CLI timed out after {timeout:g} seconds", model or "claude-cli", duration_ms=round((time.perf_counter()-started)*1000))


def _resolve(executable: str) -> str:
    return shutil.which(executable) or executable


def _prompt(request: ModelRequest, timeout: float) -> str:
    images = f"\nImage references: {json.dumps(request.images, sort_keys=True)}" if request.images else ""
    effort = f"\nRequested reasoning effort: {request.reasoning_effort}" if request.reasoning_effort else ""
    return f"{request.system_prompt or ''}\n\nOne supervised turn only. Do not execute tools or alter files. Return the requested response within {timeout:g} seconds.{effort}{images}\n\n{request.prompt}"
