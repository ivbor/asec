from __future__ import annotations

import json
from http.client import HTTPConnection
from threading import Thread

from asec.interfaces.api.server import _handler_for_app, _local_control_enabled
from asec.runtime.app import AppContext
from http.server import ThreadingHTTPServer


class RunningApiServer:
    def __init__(self, config, *, api_auth_token=None):
        self.server = ThreadingHTTPServer(("127.0.0.1", 0), _handler_for_app(AppContext(config, api_auth_token=api_auth_token)))
        self.thread = Thread(target=self.server.serve_forever, daemon=True)

    def __enter__(self):
        self.thread.start()
        return self.server.server_address

    def __exit__(self, exc_type, exc, traceback):
        self.server.shutdown()
        self.server.server_close()
        self.thread.join(timeout=2)


def _request(address, method, path, body=b"", headers=None):
    connection = HTTPConnection(*address, timeout=2)
    try:
        request_headers = {"Content-Type": "application/json"}
        request_headers.update(headers or {})
        connection.request(method, path, body=body, headers=request_headers)
        response = connection.getresponse()
        return response.status, response.getheader("Content-Type"), response.read()
    finally:
        connection.close()


def test_http_server_serves_health_and_dashboard(config):
    with RunningApiServer(config) as address:
        health_status, health_type, health_body = _request(address, "GET", "/health")
        dashboard_status, dashboard_type, dashboard_body = _request(address, "GET", "/")

    assert health_status == 200
    assert health_type == "application/json"
    assert json.loads(health_body) == {"status": "ok"}
    assert dashboard_status == 200
    assert dashboard_type == "text/html; charset=utf-8"
    assert b"ASEC Control Plane" in dashboard_body


def test_http_server_returns_json_for_malformed_request(config):
    with RunningApiServer(config) as address:
        status, content_type, body = _request(address, "POST", "/control-plane/tick", b"not-json")

    assert status == 400
    assert content_type == "application/json"
    assert json.loads(body) == {
        "error": {"code": "invalid_request", "message": "Expecting value: line 1 column 1 (char 0)"}
    }


def test_http_server_passes_authorization_headers_to_api(config):
    with RunningApiServer(config, api_auth_token="secret") as address:
        unauthorized, _, unauthorized_body = _request(address, "POST", "/control-plane/init", b"{}")
        authorized, _, authorized_body = _request(
            address,
            "POST",
            "/control-plane/init",
            b"{}",
            headers={"Authorization": "Bearer secret"},
        )

    assert unauthorized == 401
    assert json.loads(unauthorized_body)["error"]["code"] == "unauthorized"
    assert authorized == 200
    assert json.loads(authorized_body)["initialized"] is True


def test_http_server_local_control_policy_defaults_to_loopback_only():
    assert _local_control_enabled("127.0.0.1", None) is True
    assert _local_control_enabled("localhost", None) is True
    assert _local_control_enabled("::1", None) is True
    assert _local_control_enabled("0.0.0.0", None) is False
    assert _local_control_enabled("0.0.0.0", True) is True
    assert _local_control_enabled("127.0.0.1", False) is False
