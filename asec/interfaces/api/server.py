from __future__ import annotations

from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from dataclasses import replace
import asyncio
from typing import Any

from asec.runtime.app import AppContext
from asec.interfaces.gui import render_dashboard

from .routes import ApiRequest, handle_api_request_async


def serve_api(
    app: AppContext,
    *,
    host: str = "127.0.0.1",
    port: int = 8765,
    allow_local_control_routes: bool | None = None,
    api_auth_token: str | None = None,
) -> None:
    local_control_enabled = _local_control_enabled(host, allow_local_control_routes)
    handler_cls = _handler_for_app(
        replace(app, local_control_enabled=local_control_enabled, api_auth_token=api_auth_token or app.api_auth_token)
    )
    server = ThreadingHTTPServer((host, port), handler_cls)
    try:
        server.serve_forever()
    finally:
        server.server_close()


def _local_control_enabled(host: str, allow_local_control_routes: bool | None) -> bool:
    if allow_local_control_routes is not None:
        return allow_local_control_routes
    return host in {"127.0.0.1", "::1", "localhost"}


def _handler_for_app(app: AppContext) -> type[BaseHTTPRequestHandler]:
    class ApiHandler(BaseHTTPRequestHandler):
        def do_GET(self) -> None:
            self._handle()

        def do_POST(self) -> None:
            self._handle()

        def log_message(self, format: str, *args: Any) -> None:
            return

        def _handle(self) -> None:
            if self.command == "GET" and self.path == "/":
                payload = render_dashboard().encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "text/html; charset=utf-8")
                self.send_header("Content-Length", str(len(payload)))
                self.end_headers()
                self.wfile.write(payload)
                return
            length = int(self.headers.get("Content-Length", "0"))
            body = self.rfile.read(length) if length else b""
            response = asyncio.run(
                handle_api_request_async(
                    app,
                    ApiRequest(
                        method=self.command,
                        target=self.path,
                        body=body,
                        headers={key: value for key, value in self.headers.items()},
                    ),
                )
            )
            payload = response.to_json_bytes()
            self.send_response(response.status)
            self.send_header("Content-Type", response.content_type)
            self.send_header("Content-Length", str(len(payload)))
            self.end_headers()
            self.wfile.write(payload)

    return ApiHandler
