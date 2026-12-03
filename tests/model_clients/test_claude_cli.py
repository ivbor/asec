from pathlib import Path

from asec.model_clients.base import ModelRequest
from asec.model_clients.claude_cli import ClaudeCliClient, _prompt


def test_claude_prompt_preserves_supervised_contract():
    prompt = _prompt(ModelRequest(prompt="Return JSON", system_prompt="SYSTEM", images=[{"path": "shot.png"}], reasoning_effort="low"), 12)
    assert "SYSTEM" in prompt
    assert "Do not execute tools" in prompt
    assert "shot.png" in prompt


def test_claude_client_uses_model_override(tmp_path):
    client = ClaudeCliClient(model="default")
    assert client.model == "default"
    assert Path(tmp_path).exists()
