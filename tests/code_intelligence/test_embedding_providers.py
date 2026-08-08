import json

from asec.code_intelligence import (
    EmbeddingInput,
    LocalLexicalEmbeddingProvider,
    OpenAICompatibleEmbeddingProvider,
    embedding_provider_from_config,
)
from asec.runtime.config import Config, ensure_runtime_dirs


def test_embedding_provider_from_config_defaults_to_local(tmp_path):
    config = Config.from_root(tmp_path)

    provider = embedding_provider_from_config(config)

    assert isinstance(provider, LocalLexicalEmbeddingProvider)


def test_embedding_provider_from_config_loads_openai_compatible_provider(tmp_path):
    state_dir = tmp_path / ".asec"
    state_dir.mkdir()
    (state_dir / "config.toml").write_text(
        "\n".join(
            [
                "[embeddings]",
                'provider = "openai_compatible"',
                'endpoint = "http://localhost:9999/v1/embeddings"',
                'model = "fixture-embedding"',
                'api_key_env = "FIXTURE_EMBEDDING_KEY"',
                "timeout_seconds = 2",
            ]
        )
        + "\n",
        encoding="utf-8",
    )
    config = Config.from_root(tmp_path)

    provider = embedding_provider_from_config(config)

    assert isinstance(provider, OpenAICompatibleEmbeddingProvider)
    assert provider.endpoint == "http://localhost:9999/v1/embeddings"
    assert provider.model == "fixture-embedding"
    assert provider.api_key_env == "FIXTURE_EMBEDDING_KEY"
    assert provider.timeout_seconds == 2.0


def test_openai_compatible_embedding_provider_posts_request_and_parses_response(monkeypatch):
    calls = []

    class Response:
        def __enter__(self):
            return self

        def __exit__(self, exc_type, exc, traceback):
            return False

        def read(self):
            return json.dumps({"data": [{"embedding": [1, 2.5, 3]}]}).encode("utf-8")

    def fake_urlopen(request, timeout):
        calls.append((request, timeout))
        return Response()

    monkeypatch.setenv("EMBEDDING_KEY", "secret-token")
    monkeypatch.setattr("urllib.request.urlopen", fake_urlopen)
    provider = OpenAICompatibleEmbeddingProvider(
        endpoint="http://localhost:9999/v1/embeddings",
        model="fixture",
        api_key_env="EMBEDDING_KEY",
        timeout_seconds=3,
    )

    result = provider.embed(
        EmbeddingInput(
            scope_type="code_file",
            scope_path="module.py",
            content="VALUE = 1\n",
            source_hash="abc123",
        )
    )

    request, timeout = calls[0]
    assert timeout == 3
    assert request.full_url == "http://localhost:9999/v1/embeddings"
    assert request.get_header("Authorization") == "Bearer secret-token"
    assert json.loads(request.data.decode("utf-8")) == {"model": "fixture", "input": "VALUE = 1\n"}
    assert result.provider == "openai_compatible"
    assert result.dimensions == 3
    assert result.vector == [1.0, 2.5, 3.0]
    assert result.metadata == {"model": "fixture"}


def test_openai_compatible_embedding_provider_requires_configured_api_key(monkeypatch):
    monkeypatch.delenv("MISSING_EMBEDDING_KEY", raising=False)
    provider = OpenAICompatibleEmbeddingProvider(
        endpoint="http://localhost:9999/v1/embeddings",
        model="fixture",
        api_key_env="MISSING_EMBEDDING_KEY",
    )

    try:
        provider.embed(
            EmbeddingInput(
                scope_type="code_file",
                scope_path="module.py",
                content="VALUE = 1\n",
                source_hash="abc123",
            )
        )
    except ValueError as exc:
        assert "credential env var is not set" in str(exc)
    else:
        raise AssertionError("missing embedding credential was accepted")


def test_ensure_runtime_dirs_creates_default_config(tmp_path):
    config = Config.from_root(tmp_path)

    ensure_runtime_dirs(config)

    assert config.settings_path.read_text(encoding="utf-8") == '[embeddings]\nprovider = "local"\n'
