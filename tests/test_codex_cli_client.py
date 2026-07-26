import subprocess

from asec.model_clients.base import ModelRequest
from asec.model_clients.codex_cli import CodexCliClient


def test_codex_cli_client_uses_non_interactive_read_only_exec(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, *, input, cwd, capture_output, text, check):
        calls.append(
            {
                "command": command,
                "input": input,
                "cwd": cwd,
                "capture_output": capture_output,
                "text": text,
                "check": check,
            }
        )
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("subprocess.run", fake_run)
    client = CodexCliClient(executable="codex", dry_run=False)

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
    assert calls[0]["command"] == ["codex", "exec", "--sandbox", "read-only", "-"]
    assert calls[0]["cwd"] == tmp_path
    assert "SYSTEM" in calls[0]["input"]
    assert "FIXTURE" in calls[0]["input"]


def test_codex_cli_client_allows_configured_sandbox(monkeypatch, tmp_path):
    calls = []

    def fake_run(command, *, input, cwd, capture_output, text, check):
        calls.append(command)
        return subprocess.CompletedProcess(command, 0, stdout='{"ok": true}', stderr="")

    monkeypatch.setattr("subprocess.run", fake_run)
    client = CodexCliClient(executable="codex", dry_run=False, sandbox="workspace-write")

    client.complete(ModelRequest(system_prompt="SYSTEM", prompt="FIXTURE", working_directory=str(tmp_path)))

    assert calls[0] == ["codex", "exec", "--sandbox", "workspace-write", "-"]
