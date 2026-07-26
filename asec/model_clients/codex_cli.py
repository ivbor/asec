from __future__ import annotations

import subprocess
from dataclasses import dataclass
from pathlib import Path

from .base import ModelRequest, ModelResponse


@dataclass
class CodexCliClient:
    executable: str = "codex"
    dry_run: bool = True
    sandbox: str = "read-only"

    def complete(self, request: ModelRequest) -> ModelResponse:
        if self.dry_run:
            return ModelResponse(
                content=f"[dry-run codex request]\n{request.prompt}",
                exit_code=0,
                model="codex-cli",
            )
        cwd = Path(request.working_directory or ".").resolve()
        command = [self.executable, "exec", "--sandbox", self.sandbox, "-"]
        prompt = (
            f"{request.system_prompt}\n\n"
            "Use the role instructions above and answer the evaluation request below.\n\n"
            f"{request.prompt}"
        )
        completed = subprocess.run(
            command,
            input=prompt,
            cwd=cwd,
            capture_output=True,
            text=True,
            check=False,
        )
        return ModelResponse(
            content=completed.stdout,
            exit_code=completed.returncode,
            stderr=completed.stderr,
            model="codex-cli",
        )
