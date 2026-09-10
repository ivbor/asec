from __future__ import annotations

import asyncio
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
    bypass_approvals_and_sandbox: bool = True

    def complete(self, request: ModelRequest) -> ModelResponse:
        command, prompt, cwd, env, runtime_dir = self._request_execution_parts(request)
        started = time.perf_counter()
        try:
            completed = _run_codex_command(
                command,
                prompt=prompt,
                cwd=cwd,
                env=env,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            return _with_duration(_timeout_response(exc, self.model), started)
        except KeyboardInterrupt:
            return _with_duration(_interrupted_response(self.model), started)
        return _with_duration(_completed_response(completed, self.model), started)

    async def complete_async(self, request: ModelRequest) -> ModelResponse:
        command, prompt, cwd, env, runtime_dir = self._request_execution_parts(request)
        started = time.perf_counter()
        try:
            completed = await _run_codex_command_async(
                command,
                prompt=prompt,
                cwd=cwd,
                env=env,
                timeout=self.timeout_seconds,
            )
        except subprocess.TimeoutExpired as exc:
            return _with_duration(_timeout_response(exc, self.model), started)
        except KeyboardInterrupt:
            return _with_duration(_interrupted_response(self.model), started)
        return _with_duration(_completed_response(completed, self.model), started)

    def _request_execution_parts(
        self,
        request: ModelRequest,
    ) -> tuple[list[str], str, Path, dict[str, str], Path]:
        cwd = Path(request.working_directory or ".").resolve()
        runtime_dir = _runtime_dir(cwd, self.runtime_dir)
        env = _codex_subprocess_env(runtime_dir)
        command = [
            _resolve_executable(self.executable),
            "exec",
            "--ephemeral",
            *self._model_args(),
            *self._permission_args(),
            "--add-dir",
            str(runtime_dir),
            "-",
        ]
        prompt = (
            f"{request.system_prompt}\n\n"
            "Use the role instructions above and answer the evaluation request below.\n\n"
            f"{request.prompt}"
        )
        return command, prompt, cwd, env, runtime_dir

    def _permission_args(self) -> list[str]:
        if self.bypass_approvals_and_sandbox:
            return ["--dangerously-bypass-approvals-and-sandbox"]
        return ["--sandbox", self.sandbox]

    def _model_args(self) -> list[str]:
        if self.model is None or not self.model.strip():
            return []
        return ["--model", self.model.strip()]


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


def _run_codex_command(
    command: list[str],
    *,
    prompt: str,
    cwd: Path,
    env: dict[str, str],
    timeout: int | float,
) -> subprocess.CompletedProcess[str]:
    process = subprocess.Popen(
        command,
        stdin=subprocess.PIPE,
        stdout=subprocess.PIPE,
        stderr=subprocess.PIPE,
        text=True,
        cwd=cwd,
        env=env,
        start_new_session=True,
    )
    try:
        stdout, stderr = process.communicate(prompt, timeout=timeout)
    except subprocess.TimeoutExpired as exc:
        _terminate_process_group(process)
        stdout, stderr = _communicate_after_termination(process, exc)
        raise subprocess.TimeoutExpired(
            command,
            timeout,
            output=stdout or exc.output,
            stderr=stderr or exc.stderr,
        ) from exc
    return subprocess.CompletedProcess(command, process.returncode, stdout=stdout, stderr=stderr)


async def _run_codex_command_async(
    command: list[str],
    *,
    prompt: str,
    cwd: Path,
    env: dict[str, str],
    timeout: int | float,
) -> subprocess.CompletedProcess[str]:
    process = await asyncio.create_subprocess_exec(
        *command,
        stdin=asyncio.subprocess.PIPE,
        stdout=asyncio.subprocess.PIPE,
        stderr=asyncio.subprocess.PIPE,
        cwd=cwd,
        env=env,
        start_new_session=True,
    )
    try:
        stdout_bytes, stderr_bytes = await asyncio.wait_for(process.communicate(prompt.encode()), timeout=timeout)
    except TimeoutError as exc:
        _terminate_async_process_group(process)
        try:
            stdout_bytes, stderr_bytes = await asyncio.wait_for(process.communicate(), timeout=5)
        except TimeoutError:
            process.kill()
            try:
                await asyncio.wait_for(process.wait(), timeout=1)
            except (TimeoutError, ProcessLookupError):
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
    return subprocess.CompletedProcess(command, process.returncode, stdout=stdout, stderr=stderr)


def _terminate_process_group(process: subprocess.Popen[str]) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except OSError:
        process.kill()


def _communicate_after_termination(
    process: subprocess.Popen[str],
    timeout_error: subprocess.TimeoutExpired,
) -> tuple[str, str]:
    try:
        return process.communicate(timeout=5)
    except subprocess.TimeoutExpired:
        kill = getattr(process, "kill", None)
        if kill is not None:
            kill()
        wait = getattr(process, "wait", None)
        if wait is not None:
            try:
                wait(timeout=1)
            except subprocess.TimeoutExpired:
                pass
        return (
            timeout_error.output or "",
            timeout_error.stderr or "",
        )


def _terminate_async_process_group(process: asyncio.subprocess.Process) -> None:
    try:
        os.killpg(process.pid, signal.SIGKILL)
    except ProcessLookupError:
        return
    except OSError:
        process.kill()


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
    prefix = f"codex-cli model invocation timed out after {exc.timeout} seconds"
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
