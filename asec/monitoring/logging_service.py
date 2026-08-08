from __future__ import annotations

import json
import os
import socket
import time
from datetime import datetime, timezone
from pathlib import Path
from typing import Any
from urllib.parse import urlparse


def main() -> None:
    log_file = Path(os.environ.get("ASEC_LOG_FILE", "/var/log/asec/runtime.log"))
    broker_url = os.environ.get("ASEC_BROKER_URL", "")
    channel = os.environ.get("ASEC_LOG_CHANNEL", "asec.runtime.logs")
    retry_seconds = float(os.environ.get("ASEC_LOG_RETRY_SECONDS", "5"))

    sink = LogSink(log_file)
    sink.write({"event": "logging_service.started", "channel": channel, "broker_url": _redact_url(broker_url)})

    while True:
        if not broker_url:
            sink.write({"event": "logging_service.idle", "reason": "ASEC_BROKER_URL is not configured"})
            time.sleep(retry_seconds)
            continue

        try:
            _subscribe_to_redis(broker_url, channel, sink)
        except Exception as exc:  # noqa: BLE001 - this service must stay up and report failures.
            sink.write(
                {
                    "event": "logging_service.disconnected",
                    "error_type": type(exc).__name__,
                    "message": str(exc),
                    "retry_seconds": retry_seconds,
                }
            )
            time.sleep(retry_seconds)


class LogSink:
    def __init__(self, path: Path) -> None:
        self.path = path
        self.path.parent.mkdir(parents=True, exist_ok=True)

    def write(self, payload: dict[str, Any]) -> None:
        record = {"timestamp": datetime.now(timezone.utc).isoformat(), **payload}
        line = json.dumps(record, sort_keys=True)
        print(line, flush=True)
        with self.path.open("a", encoding="utf-8") as handle:
            handle.write(line + "\n")


def _subscribe_to_redis(broker_url: str, channel: str, sink: LogSink) -> None:
    parsed = urlparse(broker_url)
    if parsed.scheme != "redis":
        raise ValueError("only redis:// broker URLs are supported by the dev logging service")

    host = parsed.hostname or "localhost"
    port = parsed.port or 6379
    database = int(parsed.path.lstrip("/") or "0")

    with socket.create_connection((host, port), timeout=10) as sock:
        stream = sock.makefile("rb")
        _send_redis_command(sock, "SELECT", str(database))
        _expect_simple_success(_read_resp(stream))
        _send_redis_command(sock, "SUBSCRIBE", channel)
        sink.write({"event": "logging_service.subscribed", "channel": channel, "database": database})

        while True:
            message = _read_resp(stream)
            if not isinstance(message, list) or not message:
                continue
            kind = _decode(message[0])
            if kind == "subscribe":
                continue
            if kind == "message" and len(message) >= 3:
                sink.write(
                    {
                        "event": "broker.message",
                        "channel": _decode(message[1]),
                        "payload": _decode_payload(message[2]),
                    }
                )


def _send_redis_command(sock: socket.socket, *parts: str) -> None:
    encoded_parts = [part.encode("utf-8") for part in parts]
    payload = [f"*{len(encoded_parts)}\r\n".encode("ascii")]
    for part in encoded_parts:
        payload.append(f"${len(part)}\r\n".encode("ascii"))
        payload.append(part)
        payload.append(b"\r\n")
    sock.sendall(b"".join(payload))


def _expect_simple_success(value: Any) -> None:
    if isinstance(value, RedisError):
        raise RuntimeError(value.message)


def _read_resp(stream: Any) -> Any:
    prefix = stream.read(1)
    if not prefix:
        raise EOFError("redis connection closed")

    if prefix == b"+":
        return _read_line(stream)
    if prefix == b"-":
        return RedisError(_read_line(stream))
    if prefix == b":":
        return int(_read_line(stream))
    if prefix == b"$":
        length = int(_read_line(stream))
        if length == -1:
            return None
        data = stream.read(length)
        stream.read(2)
        return data
    if prefix == b"*":
        length = int(_read_line(stream))
        if length == -1:
            return None
        return [_read_resp(stream) for _ in range(length)]

    raise ValueError(f"unsupported redis response prefix: {prefix!r}")


def _read_line(stream: Any) -> str:
    return stream.readline().rstrip(b"\r\n").decode("utf-8", errors="replace")


def _decode(value: Any) -> str:
    if isinstance(value, bytes):
        return value.decode("utf-8", errors="replace")
    return str(value)


def _decode_payload(value: Any) -> Any:
    text = _decode(value)
    try:
        return json.loads(text)
    except json.JSONDecodeError:
        return text


def _redact_url(value: str) -> str:
    parsed = urlparse(value)
    if parsed.password is None:
        return value
    netloc = parsed.hostname or ""
    if parsed.port is not None:
        netloc = f"{netloc}:{parsed.port}"
    if parsed.username:
        netloc = f"{parsed.username}:***@{netloc}"
    return parsed._replace(netloc=netloc).geturl()


class RedisError:
    def __init__(self, message: str) -> None:
        self.message = message


if __name__ == "__main__":
    main()
