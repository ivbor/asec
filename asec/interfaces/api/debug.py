from __future__ import annotations

import io
from contextlib import redirect_stderr, redirect_stdout
from typing import Any

from asec.runtime.app import AppContext

from . import parsing
from .errors import InvalidRequest
from .types import ApiResponse


def debug_cli(app: AppContext, body: dict[str, Any]) -> ApiResponse:
    from asec.cli import main as cli_main

    argv = parsing.body_list_required(body, "argv")
    if not argv:
        raise InvalidRequest("argv is required")
    if argv[0] == "debug":
        raise InvalidRequest("argv must omit the debug prefix")
    if "--root" in argv:
        raise InvalidRequest("debug argv cannot override root")
    stdout = io.StringIO()
    stderr = io.StringIO()
    exit_code = 0
    with redirect_stdout(stdout), redirect_stderr(stderr):
        try:
            cli_main(["--root", str(app.config.root), "debug", *argv])
        except SystemExit as exc:
            code = exc.code
            exit_code = code if isinstance(code, int) else 1
    return ApiResponse(
        200 if exit_code == 0 else 400,
        {
            "argv": ["debug", *argv],
            "exit_code": exit_code,
            "stdout": stdout.getvalue(),
            "stderr": stderr.getvalue(),
        },
    )
