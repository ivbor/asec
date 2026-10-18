from __future__ import annotations


class JsonRpcClientError(ValueError):
    code = -32000


class JsonRpcInvalidParams(JsonRpcClientError):
    code = -32602


class JsonRpcNotFound(JsonRpcClientError):
    code = -32004


class JsonRpcMethodNotFound(JsonRpcClientError):
    code = -32601


def json_rpc_error(request_id: object, exc: JsonRpcClientError) -> dict[str, object]:
    return {"jsonrpc": "2.0", "id": request_id, "error": {"code": exc.code, "message": str(exc)}}
