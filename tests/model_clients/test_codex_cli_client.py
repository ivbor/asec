import asyncio
import os
import subprocess
import sys
import time
from pathlib import Path

from asec.model_clients.base import ModelRequest, ModelResponse
from asec.model_clients.codex_cli import CodexCliClient, _run_codex_command_async, _sanitized_path
from asec.model_clients.dry_run import DryRunModelClient


def complete(client, request: ModelRequest) -> ModelResponse:
    return asyncio.run(client.complete(request))


def test_codex_cli_client_uses_single_response_restricted_exec_by_default(monkeypatch, tmp_path):
    calls = []

    async def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append(
            {
                "command": command,
                "prompt": prompt,
                "cwd": cwd,
                "env": env,
                "timeout": timeout,
            }
        )
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex")

    response = complete(client,
        ModelRequest(
            system_prompt="SYSTEM",
            prompt="FIXTURE",
            working_directory=str(tmp_path),
        )
    )

    assert response.content == '{"ok": true}'
    assert response.exit_code == 0
    assert response.model == "codex-cli"
    assert calls[0]["command"][0].endswith("codex")
    assert calls[0]["command"][1:] == [
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--ignore-rules",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "-",
    ]
    assert calls[0]["cwd"] == tmp_path
    assert "SYSTEM" in calls[0]["prompt"]
    assert "FIXTURE" in calls[0]["prompt"]
    assert "exactly one supervised model turn" in calls[0]["prompt"]
    assert "Do not run shell commands" in calls[0]["prompt"]
    assert "Hard deadline: emit the final response within 120 seconds." in calls[0]["prompt"]
    assert calls[0]["env"]["TMPDIR"] == str(tmp_path / ".asec" / "codex-cli" / "tmp")
    assert calls[0]["env"]["XDG_RUNTIME_DIR"] == str(tmp_path / ".asec" / "codex-cli" / "runtime")
    assert calls[0]["env"]["XDG_CACHE_HOME"] == str(tmp_path / ".asec" / "codex-cli" / "cache")
    assert calls[0]["timeout"] == 120
    assert (tmp_path / ".asec" / "codex-cli" / "tmp").is_dir()
    assert (tmp_path / ".asec" / "codex-cli" / "runtime").is_dir()
    assert (tmp_path / ".asec" / "codex-cli" / "cache").is_dir()


def test_dry_run_model_client_is_explicit_prompt_echo():
    client = DryRunModelClient()

    response = complete(client, ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE"))

    assert response.content == "[dry-run model request]\nFIXTURE"
    assert response.exit_code == 0
    assert response.model == "dry-run"


def test_dry_run_model_client_supports_async_completion():
    client = DryRunModelClient()

    response = complete(client, ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE"))

    assert response.content == "[dry-run model request]\nFIXTURE"
    assert response.exit_code == 0
    assert response.model == "dry-run"


def test_codex_cli_client_includes_image_references_in_prompt(monkeypatch, tmp_path):
    calls = []

    async def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append({"prompt": prompt})
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex")

    complete(
        client,
        ModelRequest(
            system_prompt="SYSTEM",
            prompt="FIXTURE",
            working_directory=str(tmp_path),
            images=[
                {
                    "kind": "reference_image",
                    "viewport": 375,
                    "path": "artifacts/reference-375.png",
                    "description": "target mobile frame",
                }
            ],
        ),
    )

    assert "Image/artifact references supplied with this request" in calls[0]["prompt"]
    assert "artifacts/reference-375.png" in calls[0]["prompt"]
    assert "target mobile frame" in calls[0]["prompt"]


def test_codex_cli_client_allows_configured_sandbox_and_timeout(monkeypatch, tmp_path):
    calls = []

    async def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append((command, timeout))
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(
        executable="codex",
        sandbox="workspace-write",
        timeout_seconds=12,
    )

    response = complete(client, ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    command, timeout = calls[0]
    assert command[0].endswith("codex")
    assert command[1:] == [
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--ignore-rules",
            "--skip-git-repo-check",
            "--sandbox",
            "workspace-write",
            "-",
        ]
    assert timeout == 12
    assert response.duration_ms is not None
    assert response.duration_ms >= 0


def test_codex_cli_client_async_completion_uses_async_subprocess_runner(monkeypatch, tmp_path):
    calls = []

    async def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append(
            {
                "command": command,
                "prompt": prompt,
                "cwd": cwd,
                "env": env,
                "timeout": timeout,
            }
        )
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex", timeout_seconds=9)

    response = asyncio.run(
        client.complete(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))
    )

    assert response.content == '{"ok": true}'
    assert response.exit_code == 0
    assert calls[0]["command"][0].endswith("codex")
    assert calls[0]["command"][1:] == [
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--ignore-rules",
        "--skip-git-repo-check",
        "--sandbox",
        "read-only",
        "-",
    ]
    assert calls[0]["cwd"] == tmp_path
    assert calls[0]["timeout"] == 9


def test_codex_cli_client_async_completion_classifies_timeout(monkeypatch, tmp_path):
    async def fake_run(command, *, prompt, cwd, env, timeout):
        raise subprocess.TimeoutExpired(command, timeout, output=b"partial", stderr=b"still running")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex", timeout_seconds=7)

    response = asyncio.run(
        client.complete(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))
    )

    assert response.content == "partial"
    assert response.exit_code == 124
    assert "timed out after 7 seconds" in response.stderr
    assert "still running" in response.stderr


def test_codex_cli_client_classifies_subprocess_timeout(monkeypatch, tmp_path):
    async def fake_run(command, *, prompt, cwd, env, timeout):
        raise subprocess.TimeoutExpired(command, timeout, output=b"partial", stderr=b"still running")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex", timeout_seconds=5)

    response = complete(client, ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    assert response.content == "partial"
    assert response.exit_code == 124
    assert "timed out after 5 seconds" in response.stderr
    assert "still running" in response.stderr
    assert response.model == "codex-cli"


def test_codex_cli_client_can_pin_model(monkeypatch, tmp_path):
    calls = []

    async def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex", model="gpt-5-codex")

    response = complete(client, ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    assert response.model == "gpt-5-codex"
    assert calls[0][0].endswith("codex")
    assert calls[0][1:] == [
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--ignore-rules",
        "--skip-git-repo-check",
        "--model",
        "gpt-5-codex",
        "--sandbox",
        "read-only",
        "-",
    ]


def test_codex_cli_client_allows_request_model_override_and_effort_note(monkeypatch, tmp_path):
    calls = []

    async def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append({"command": command, "prompt": prompt})
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex", model="configured-model")

    response = complete(
        client,
        ModelRequest(
            system_prompt="SYSTEM",
            prompt="FIXTURE",
            working_directory=str(tmp_path),
            model="request-model",
            reasoning_effort="high",
        ),
    )

    assert response.model == "request-model"
    assert calls[0]["command"][1:8] == [
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--ignore-rules",
        "--skip-git-repo-check",
        "--model",
        "request-model",
    ]
    assert "Requested reasoning effort: high" in calls[0]["prompt"]


def test_codex_cli_client_clamps_to_hard_first_response_deadline(monkeypatch, tmp_path):
    calls = []

    async def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append(timeout)
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex", timeout_seconds=1800, first_response_timeout_seconds=45)

    complete(client, ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    assert calls == [45]


def test_codex_cli_watchdog_kills_a_hung_process_without_event_loop_timeout():
    started = time.monotonic()

    try:
        asyncio.run(
            _run_codex_command_async(
                [sys.executable, "-c", "import time; time.sleep(10)"],
                prompt="",
                cwd=Path.cwd(),
                env=os.environ.copy(),
                timeout=0.05,
            )
        )
    except subprocess.TimeoutExpired:
        pass
    else:
        raise AssertionError("expected watchdog timeout")

    assert time.monotonic() - started < 2


def test_codex_cli_client_resolves_executable_before_path_sanitization(monkeypatch, tmp_path):
    calls = []
    resolved = tmp_path / "bin" / "codex"

    async def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append({"command": command, "env": env})
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli.shutil.which", lambda executable: str(resolved))
    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex")

    complete(client, ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    assert calls[0]["command"][0] == str(resolved)
    assert "/codex-path" not in calls[0]["env"]["PATH"]


def test_codex_cli_client_converts_nested_interrupt_to_model_failure(monkeypatch, tmp_path):
    async def interrupted_run(command, *, prompt, cwd, env, timeout):
        raise KeyboardInterrupt

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", interrupted_run)
    response = complete(CodexCliClient(executable="codex"),
        ModelRequest(system_prompt="SYSTEM", prompt="PROMPT", working_directory=str(tmp_path))
    )

    assert response.exit_code == 130
    assert "interrupted" in response.stderr.lower()


def test_codex_cli_client_adds_outer_sandbox_hint_for_read_only_init_failure(monkeypatch, tmp_path):
    async def fake_run(command, *, prompt, cwd, env, timeout):
        return subprocess.CompletedProcess(
            command,
            1,
            stdout="",
            stderr="Error: failed to initialize in-process app-server client: Read-only file system (os error 30)",
        )

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex", sandbox="danger-full-access")

    response = complete(client, ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    assert response.exit_code == 1
    assert "parent process is still sandboxed read-only" in response.stderr
    assert "run the server or worker command with outer escalation" in response.stderr


def test_codex_cli_client_allows_configured_runtime_dir(monkeypatch, tmp_path):
    calls = []
    runtime_dir = tmp_path / "runtime"

    async def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append(env)
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex", runtime_dir=str(runtime_dir))

    complete(client, ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    assert calls[0]["TMPDIR"] == str(runtime_dir / "tmp")
    assert calls[0]["XDG_RUNTIME_DIR"] == str(runtime_dir / "runtime")
    assert calls[0]["XDG_CACHE_HOME"] == str(runtime_dir / "cache")


def test_codex_cli_client_drops_outer_session_runtime_flags(monkeypatch, tmp_path):
    calls = []
    for name in [
        "CODEX_CI",
        "CODEX_PERMISSION_PROFILE",
        "CODEX_SANDBOX_NETWORK_DISABLED",
        "CODEX_THREAD_ID",
    ]:
        monkeypatch.setenv(name, "outer")

    async def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append(env)
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command_async", fake_run)
    client = CodexCliClient(executable="codex")

    complete(client, ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    for name in [
        "CODEX_CI",
        "CODEX_PERMISSION_PROFILE",
        "CODEX_SANDBOX_NETWORK_DISABLED",
        "CODEX_THREAD_ID",
    ]:
        assert name not in calls[0]


def test_codex_cli_client_sanitizes_ephemeral_path_entries():
    path = os.pathsep.join(
        [
            "/home/user/.codex/tmp/arg0/codex-arg",
            "/opt/codex-path",
            "/usr/local/bin",
            "/usr/bin",
        ]
    )

    assert _sanitized_path(path) == os.pathsep.join(["/usr/local/bin", "/usr/bin"])
