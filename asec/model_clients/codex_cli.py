from __future__ import annotations

import asyncio
import json
import os
import signal
import shutil
import subprocess
import time
from dataclasses import dataclass
from pathlib import Path

from .base import ModelRequest, ModelResponse


@dataclass
class CodexCliClient:
    executable: str = "codex"
    model: str | None = None
    sandbox: str = "read-only"
    runtime_dir: str | None = None
    timeout_seconds: int | float = 300

    async def complete(self, request: ModelRequest) -> ModelResponse:
        timeout = self._timeout_seconds()
        command, prompt, cwd, env, runtime_dir, effective_model = self._request_execution_parts(request, timeout=timeout)
        started = time.perf_counter()
        try:
            completed = await _run_codex_command_async(
                command,
                prompt=prompt,
                cwd=cwd,
                env=env,
                timeout=timeout,
            )
        except subprocess.TimeoutExpired as exc:
            return _with_duration(_timeout_response(exc, effective_model), started)
        except KeyboardInterrupt:
            return _with_duration(_interrupted_response(effective_model), started)
        return _with_duration(_completed_response(completed, effective_model), started)

    def _request_execution_parts(
        self,
        request: ModelRequest,
        *,
        timeout: float,
    ) -> tuple[list[str], str, Path, dict[str, str], Path, str | None]:
        cwd = Path(request.working_directory or ".").resolve()
        runtime_dir = _runtime_dir(cwd, self.runtime_dir)
        env = _codex_subprocess_env(runtime_dir)
        effective_model = _effective_model(request.model, self.model)
        command = [
            _resolve_executable(self.executable),
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            *self._model_args(effective_model),
            *self._permission_args(),
            "-",
        ]
        prompt = (
            f"{request.system_prompt}\n\n"
            f"{_single_response_guardrail(timeout)}"
            f"{_reasoning_effort_section(request.reasoning_effort)}"
            f"{_image_reference_section(request.images)}"
            f"{request.prompt}"
        )
        return command, prompt, cwd, env, runtime_dir, effective_model

    def _timeout_seconds(self) -> float:
        timeout = float(self.timeout_seconds)
        if timeout <= 0:
            raise ValueError("Codex response timeout must be positive")
        return timeout

    def _permission_args(self) -> list[str]:
        return ["--sandbox", self.sandbox]

    def _model_args(self, model: str | None) -> list[str]:
        if model is None or not model.strip():
            return []
        return ["--model", model.strip()]


def _runtime_dir(cwd: Path, configured: str | None) -> Path:
    if configured:
        return Path(configured).expanduser().resolve()
    return cwd / ".asec" / "codex-cli"


def _codex_subprocess_env(runtime_dir: Path) -> dict[str, str]:
    tmp_dir = runtime_dir / "tmp"
    runtime_path = runtime_dir / "runtime"
    cache_dir = runtime_dir / "cache"
    for path in [tmp_dir, runtime_path, cache_dir]:
        path.mkdir(parents=True, exist_ok=True)

    env = dict(os.environ)
    env["TMPDIR"] = str(tmp_dir)
    env["XDG_RUNTIME_DIR"] = str(runtime_path)
    env["XDG_CACHE_HOME"] = str(cache_dir)
    env["PATH"] = _sanitized_path(env.get("PATH", ""))
    for name in [
        "CODEX_CI",
        "CODEX_PERMISSION_PROFILE",
        "CODEX_SANDBOX_NETWORK_DISABLED",
        "CODEX_THREAD_ID",
    ]:
        env.pop(name, None)
    return env


async def _run_codex_command_async(
    command: list[str],
    *,
    prompt: str,
    cwd: Path,
    env: dict[str, str],
    timeout: int | float,
) -> subprocess.CompletedProcess[str]:
    # Keep the one model deadline at the transport boundary.  Running Popen
    # through ``to_thread`` made the outer coroutine unable to enforce that
    # deadline if process setup or collection wedged in the worker thread.
    # The native asyncio subprocess remains cancellable by the event loop and
    # still owns exactly the same subprocess/process-group timeout.
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd,
        env=env,
        start_new_session=True,
    )
    communicate = asyncio.create_task(process.communicate(prompt.encode()))
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(asyncio.shield(communicate), timeout=timeout)
    except TimeoutError as exc:
        _terminate_process_group(process)
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(communicate, timeout=5)
        except TimeoutError:
            if process.returncode is None:
                process.kill()
            try:
                await asyncio.wait_for(process.wait(), timeout=1)
            except TimeoutError:
                pass
            communicate.cancel()
            try:
                await communicate
            except asyncio.CancelledError:
                pass
            stdout_bytes, stderr_bytes = b"", b""
        raise subprocess.TimeoutExpired(
            command,
            timeout,
            output=_decode_timeout_output(stdout_bytes),
            stderr=_decode_timeout_output(stderr_bytes),
        ) from exc
    stdout = stdout_bytes.decode("utf-8", errors="replace") if stdout_bytes else ""
    stderr = stderr_bytes.decode("utf-8", errors="replace") if stderr_bytes else ""
    return subprocess.CompletedProcess(command, process.returncode or 0, stdout=stdout, stderr=stderr)


def _terminate_process_group(process: asyncio.subprocess.Process) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except OSError:
        process.kill()


def _single_response_guardrail(timeout_seconds: float) -> str:
    return (
        "This is exactly one supervised model turn. Return the requested final response immediately.\n"
        "Do not run shell commands, inspect or modify files, browse, use MCP/apps/skills, spawn subagents, "
        "or enter an autonomous agent loop. The caller owns all tools and will provide tool results in a later turn.\n"
        f"Hard deadline: emit the final response within {timeout_seconds:g} seconds.\n"
        "Use only the supplied prompt and context. If that context is insufficient, return a precise blocker in the "
        "requested response format.\n\n"
    )


def _timeout_response(exc: subprocess.TimeoutExpired, model: str | None = None) -> ModelResponse:
    return ModelResponse(
        content=_decode_timeout_output(exc.stdout),
        exit_code=124,
        stderr=_timeout_stderr(exc),
        model=_response_model(model),
    )


def _interrupted_response(model: str | None = None) -> ModelResponse:
    return ModelResponse(
        content="",
        exit_code=130,
        stderr="Codex subprocess interrupted before producing a response",
        model=_response_model(model),
    )


def _completed_response(completed: subprocess.CompletedProcess[str], model: str | None = None) -> ModelResponse:
    return ModelResponse(
        content=completed.stdout,
        exit_code=completed.returncode,
        stderr=_with_outer_sandbox_hint(completed.stderr),
        model=_response_model(model),
    )


def _with_duration(response: ModelResponse, started: float) -> ModelResponse:
    return ModelResponse(**{**response.__dict__, "duration_ms": round((time.perf_counter() - started) * 1000)})


def _response_model(model: str | None) -> str:
    return model.strip() if isinstance(model, str) and model.strip() else "codex-cli"


def _resolve_executable(executable: str) -> str:
    candidate = Path(executable).expanduser()
    if candidate.parent != Path("."):
        return str(candidate.resolve())
    resolved = shutil.which(executable)
    return resolved or executable


def _effective_model(request_model: str | None, client_model: str | None) -> str | None:
    if isinstance(request_model, str) and request_model.strip():
        return request_model.strip()
    if isinstance(client_model, str) and client_model.strip():
        return client_model.strip()
    return None


def _reasoning_effort_section(reasoning_effort: str | None) -> str:
    if not isinstance(reasoning_effort, str) or not reasoning_effort.strip():
        return ""
    effort = reasoning_effort.strip()
    return (
        f"Requested reasoning effort: {effort}.\n"
        "If this adapter cannot set provider reasoning controls directly, treat this as the operator's effort "
        "preference for this request.\n\n"
    )


def _image_reference_section(images: list[dict[str, object]]) -> str:
    if not images:
        return ""
    return (
        "Image/artifact references supplied with this request:\n"
        f"{json.dumps(images, sort_keys=True)}\n\n"
        "Use these paths or refs as visual inputs when the requested task depends on screenshots, overlays, diffs, "
        "heatmaps, or design/reference images.\n\n"
    )


def _sanitized_path(path_value: str) -> str:
    parts = []
    for part in path_value.split(os.pathsep):
        if not part:
            continue
        if "/.codex/tmp/" in part:
            continue
        if part.endswith("/codex-path"):
            continue
        parts.append(part)
    if parts:
        return os.pathsep.join(parts)
    fallback = shutil.which("codex")
    if fallback:
        return str(Path(fallback).parent)
    return os.defpath


def _timeout_stderr(exc: subprocess.TimeoutExpired) -> str:
    stderr = _decode_timeout_output(exc.stderr)
    prefix = f"codex-cli model invocation timed out after {float(exc.timeout):g} seconds"
    return f"{prefix}\n{stderr}" if stderr else prefix


def _decode_timeout_output(value: str | bytes | None) -> str:
    if value is None:
        return ""
    if isinstance(value, bytes):
        return value.decode(errors="replace")
    return value


def _with_outer_sandbox_hint(stderr: str) -> str:
    if "failed to initialize in-process app-server client: Read-only file system" not in stderr:
        return stderr
    hint = (
        "Nested Codex could not initialize because the parent process is still sandboxed read-only. "
        "Codex sandbox flags cannot elevate the parent process; run the server or worker command with outer escalation."
    )
    return f"{stderr}\n{hint}" if stderr else hint
