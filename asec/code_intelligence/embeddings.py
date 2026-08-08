from __future__ import annotations

import hashlib
import json
import math
import os
import re
import urllib.request
from dataclasses import dataclass, field
from typing import Protocol

from asec.runtime.config import Config


LOCAL_LEXICAL_EMBEDDING_DIMENSIONS = 32
TOKEN_PATTERN = re.compile(r"[A-Za-z_][A-Za-z0-9_]*")


@dataclass(frozen=True)
class EmbeddingInput:
    scope_type: str
    scope_path: str
    content: str
    source_hash: str
    metadata: dict[str, str] = field(default_factory=dict)


@dataclass(frozen=True)
class EmbeddingResult:
    provider: str
    dimensions: int
    vector: list[float]
    metadata: dict[str, str] = field(default_factory=dict)


class EmbeddingProvider(Protocol):
    name: str

    def embed(self, item: EmbeddingInput) -> EmbeddingResult:
        ...


class LocalLexicalEmbeddingProvider:
    name = "local_lexical_hash"

    def embed(self, item: EmbeddingInput) -> EmbeddingResult:
        return EmbeddingResult(
            provider=self.name,
            dimensions=LOCAL_LEXICAL_EMBEDDING_DIMENSIONS,
            vector=_lexical_embedding(item.content),
        )


@dataclass(frozen=True)
class OpenAICompatibleEmbeddingProvider:
    endpoint: str
    model: str
    api_key_env: str | None = None
    timeout_seconds: float = 30.0
    name: str = "openai_compatible"

    def embed(self, item: EmbeddingInput) -> EmbeddingResult:
        payload = {"model": self.model, "input": item.content}
        headers = {"Content-Type": "application/json"}
        if self.api_key_env:
            api_key = os.environ.get(self.api_key_env)
            if not api_key:
                raise ValueError(f"embedding provider credential env var is not set: {self.api_key_env}")
            headers["Authorization"] = f"Bearer {api_key}"
        request = urllib.request.Request(
            self.endpoint,
            data=json.dumps(payload).encode("utf-8"),
            headers=headers,
            method="POST",
        )
        with urllib.request.urlopen(request, timeout=self.timeout_seconds) as response:
            response_payload = json.loads(response.read().decode("utf-8"))
        vector = _extract_embedding_vector(response_payload)
        return EmbeddingResult(
            provider=self.name,
            dimensions=len(vector),
            vector=vector,
            metadata={"model": self.model},
        )


def embedding_provider_from_config(config: Config) -> EmbeddingProvider:
    settings = config.section("embeddings")
    provider = str(settings.get("provider", "local")).strip().lower()
    if provider in {"local", "local_lexical_hash"}:
        return LocalLexicalEmbeddingProvider()
    if provider in {"openai_compatible", "http_openai_compatible"}:
        endpoint = _required_string(settings, "endpoint", provider)
        model = _required_string(settings, "model", provider)
        api_key_env = settings.get("api_key_env")
        if api_key_env is not None and not isinstance(api_key_env, str):
            raise ValueError("embedding provider setting api_key_env must be a string")
        timeout_seconds = settings.get("timeout_seconds", 30.0)
        if not isinstance(timeout_seconds, int | float):
            raise ValueError("embedding provider setting timeout_seconds must be a number")
        return OpenAICompatibleEmbeddingProvider(
            endpoint=endpoint,
            model=model,
            api_key_env=api_key_env,
            timeout_seconds=float(timeout_seconds),
        )
    raise ValueError(f"unsupported embedding provider: {provider}")


def _lexical_embedding(content: str) -> list[float]:
    values = [0.0] * LOCAL_LEXICAL_EMBEDDING_DIMENSIONS
    for token in TOKEN_PATTERN.findall(content.lower()):
        digest = hashlib.sha256(token.encode("utf-8")).digest()
        index = int.from_bytes(digest[:2], "big") % LOCAL_LEXICAL_EMBEDDING_DIMENSIONS
        sign = 1.0 if digest[2] % 2 == 0 else -1.0
        values[index] += sign
    magnitude = math.sqrt(sum(value * value for value in values))
    if magnitude == 0:
        return values
    return [round(value / magnitude, 6) for value in values]


def _extract_embedding_vector(payload: object) -> list[float]:
    if isinstance(payload, dict):
        direct_vector = payload.get("embedding") or payload.get("vector")
        if direct_vector is not None:
            return _validate_vector(direct_vector)
        data = payload.get("data")
        if isinstance(data, list) and data:
            first = data[0]
            if isinstance(first, dict) and "embedding" in first:
                return _validate_vector(first["embedding"])
    raise ValueError("embedding provider response did not include an embedding vector")


def _validate_vector(value: object) -> list[float]:
    if not isinstance(value, list):
        raise ValueError("embedding provider vector must be a list")
    vector: list[float] = []
    for item in value:
        if not isinstance(item, int | float):
            raise ValueError("embedding provider vector values must be numeric")
        vector.append(float(item))
    return vector


def _required_string(settings: dict[str, object], key: str, provider: str) -> str:
    value = settings.get(key)
    if not isinstance(value, str) or not value.strip():
        raise ValueError(f"embedding provider {provider} requires string setting {key}")
    return value
