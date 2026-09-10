import asyncio
import os
import subprocess

from asec.model_clients.base import ModelRequest, ModelResponse, complete_model_async
from asec.model_clients.codex_cli import CodexCliClient, _run_codex_command, _sanitized_path
from asec.model_clients.dry_run import DryRunModelClient


def test_codex_cli_client_uses_non_interactive_privileged_exec_by_default(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, *, prompt, cwd, env, timeout):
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

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command", fake_run)
    client = CodexCliClient(executable="codex")

    response = client.complete(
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
        "--dangerously-bypass-approvals-and-sandbox",
        "--add-dir",
        str(tmp_path / ".asec" / "codex-cli"),
        "-",
    ]
    assert calls[0]["cwd"] == tmp_path
    assert "SYSTEM" in calls[0]["prompt"]
    assert "FIXTURE" in calls[0]["prompt"]
    assert calls[0]["env"]["TMPDIR"] == str(tmp_path / ".asec" / "codex-cli" / "tmp")
    assert calls[0]["env"]["XDG_RUNTIME_DIR"] == str(tmp_path / ".asec" / "codex-cli" / "runtime")
    assert calls[0]["env"]["XDG_CACHE_HOME"] == str(tmp_path / ".asec" / "codex-cli" / "cache")
    assert calls[0]["timeout"] == 300
    assert (tmp_path / ".asec" / "codex-cli" / "tmp").is_dir()
    assert (tmp_path / ".asec" / "codex-cli" / "runtime").is_dir()
    assert (tmp_path / ".asec" / "codex-cli" / "cache").is_dir()


def test_dry_run_model_client_is_explicit_prompt_echo():
    client = DryRunModelClient()

    response = client.complete(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE"))

    assert response.content == "[dry-run model request]\nFIXTURE"
    assert response.exit_code == 0
    assert response.model == "dry-run"


def test_complete_model_async_uses_client_async_method():
    class AsyncClient:
        async def complete_async(self, request: ModelRequest) -> ModelResponse:
            return ModelResponse(content=f"async:{request.prompt}", exit_code=0, model="async-fixture")

    response = asyncio.run(complete_model_async(AsyncClient(), ModelRequest(prompt="FIXTURE")))

    assert response.content == "async:FIXTURE"
    assert response.model == "async-fixture"


def test_complete_model_async_falls_back_to_sync_client():
    class SyncClient:
        def complete(self, request: ModelRequest) -> ModelResponse:
            return ModelResponse(content=f"sync:{request.prompt}", exit_code=0, model="sync-fixture")

    response = asyncio.run(complete_model_async(SyncClient(), ModelRequest(prompt="FIXTURE")))

    assert response.content == "sync:FIXTURE"
    assert response.model == "sync-fixture"


def test_dry_run_model_client_supports_async_completion():
    client = DryRunModelClient()

    response = asyncio.run(client.complete_async(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE")))

    assert response.content == "[dry-run model request]\nFIXTURE"
    assert response.exit_code == 0
    assert response.model == "dry-run"


def test_codex_cli_client_allows_configured_sandbox_and_timeout_when_bypass_is_disabled(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append((command, timeout))
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command", fake_run)
    client = CodexCliClient(
        executable="codex",
        sandbox="workspace-write",
        timeout_seconds=12,
        bypass_approvals_and_sandbox=False,
    )

    response = client.complete(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    command, timeout = calls[0]
    assert command[0].endswith("codex")
    assert command[1:] == [
            "exec",
            "--ephemeral",
            "--sandbox",
            "workspace-write",
            "--add-dir",
            str(tmp_path / ".asec" / "codex-cli"),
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
        client.complete_async(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))
    )

    assert response.content == '{"ok": true}'
    assert response.exit_code == 0
    assert calls[0]["command"][0].endswith("codex")
    assert calls[0]["command"][1:] == [
        "exec",
        "--ephemeral",
        "--dangerously-bypass-approvals-and-sandbox",
        "--add-dir",
        str(tmp_path / ".asec" / "codex-cli"),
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
        client.complete_async(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))
    )

    assert response.content == "partial"
    assert response.exit_code == 124
    assert "timed out after 7 seconds" in response.stderr
    assert "still running" in response.stderr


def test_codex_cli_client_classifies_subprocess_timeout(monkeypatch, tmp_path):
    def fake_run(command, *, prompt, cwd, env, timeout):
        raise subprocess.TimeoutExpired(command, timeout, output=b"partial", stderr=b"still running")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command", fake_run)
    client = CodexCliClient(executable="codex", timeout_seconds=5)

    response = client.complete(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    assert response.content == "partial"
    assert response.exit_code == 124
    assert "timed out after 5 seconds" in response.stderr
    assert "still running" in response.stderr
    assert response.model == "codex-cli"


def test_codex_cli_client_can_pin_model(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command", fake_run)
    client = CodexCliClient(executable="codex", model="gpt-5-codex")

    response = client.complete(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    assert response.model == "gpt-5-codex"
    assert calls[0][0].endswith("codex")
    assert calls[0][1:] == [
        "exec",
        "--ephemeral",
        "--model",
        "gpt-5-codex",
        "--dangerously-bypass-approvals-and-sandbox",
        "--add-dir",
        str(tmp_path / ".asec" / "codex-cli"),
        "-",
    ]


def test_codex_cli_client_resolves_executable_before_path_sanitization(monkeypatch, tmp_path):
    calls = []
    resolved = tmp_path / "bin" / "codex"

    def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append({"command": command, "env": env})
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli.shutil.which", lambda executable: str(resolved))
    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command", fake_run)
    client = CodexCliClient(executable="codex")

    client.complete(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    assert calls[0]["command"][0] == str(resolved)
    assert "/codex-path" not in calls[0]["env"]["PATH"]


def test_run_codex_command_kills_process_group_on_timeout(monkeypatch, tmp_path):
    calls = []

    class FakeProcess:
        pid = 12345
        returncode = None

        def kill(self):
            calls.append({"kill": True})
            self.returncode = -9

        def wait(self, timeout=None):
            calls.append({"wait": timeout})
            return self.returncode

        def communicate(self, prompt=None, timeout=None):
            calls.append({"prompt": prompt, "timeout": timeout})
            if timeout == 1:
                raise subprocess.TimeoutExpired(["codex"], timeout, output="partial", stderr="still running")
            self.returncode = -9
            return "partial", "killed"

    def fake_popen(command, **kwargs):
        calls.append({"command": command, **kwargs})
        return FakeProcess()

    monkeypatch.setattr("subprocess.Popen", fake_popen)
    monkeypatch.setattr("os.killpg", lambda pid, sig: calls.append({"killpg": pid, "signal": sig}))

    try:
        _run_codex_command(["codex"], prompt="PROMPT", cwd=tmp_path, env={}, timeout=1)
    except subprocess.TimeoutExpired as exc:
        assert exc.output == "partial"
        assert exc.stderr == "killed"
    else:
        raise AssertionError("expected timeout")

    assert calls[0]["stdin"] == subprocess.PIPE
    assert calls[0]["start_new_session"] is True
    assert {"prompt": "PROMPT", "timeout": 1} in calls
    assert any(call.get("killpg") == 12345 for call in calls)


def test_codex_cli_client_converts_nested_interrupt_to_model_failure(monkeypatch, tmp_path):
    def interrupted_run(command, *, prompt, cwd, env, timeout):
        raise KeyboardInterrupt

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command", interrupted_run)
    response = CodexCliClient(executable="codex").complete(
        ModelRequest(system_prompt="SYSTEM", prompt="PROMPT", working_directory=str(tmp_path))
    )

    assert response.exit_code == 130
    assert "interrupted" in response.stderr.lower()


def test_codex_cli_client_adds_outer_sandbox_hint_for_read_only_init_failure(monkeypatch, tmp_path):
    def fake_run(command, *, prompt, cwd, env, timeout):
        return subprocess.CompletedProcess(
            command,
            1,
            stdout="",
            stderr="Error: failed to initialize in-process app-server client: Read-only file system (os error 30)",
        )

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command", fake_run)
    client = CodexCliClient(executable="codex", sandbox="danger-full-access")

    response = client.complete(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    assert response.exit_code == 1
    assert "parent process is still sandboxed read-only" in response.stderr
    assert "run the server or worker command with outer escalation" in response.stderr


def test_codex_cli_client_allows_configured_runtime_dir(monkeypatch, tmp_path):
    calls = []
    runtime_dir = tmp_path / "runtime"

    def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append(env)
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command", fake_run)
    client = CodexCliClient(executable="codex", runtime_dir=str(runtime_dir))

    client.complete(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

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

    def fake_run(command, *, prompt, cwd, env, timeout):
        calls.append(env)
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("asec.model_clients.codex_cli._run_codex_command", fake_run)
    client = CodexCliClient(executable="codex")

    client.complete(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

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
