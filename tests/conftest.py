import pytest


@pytest.fixture(autouse=True)
def isolate_local_cloud_credentials(monkeypatch, tmp_path):
    """Tests never read or forward the person's real cloud credentials."""
    import tronclass.config
    import tronclass.connection_store
    monkeypatch.setattr(tronclass.config, "SECRETS_PATH", tmp_path / "no-secrets.toml")
    monkeypatch.setattr(tronclass.connection_store, "CONNECTION_PATH", tmp_path / "remote-connection.dpapi")
    for name in ("LLM_PROVIDER", "LLM_MAX_TOKENS", "OLLAMA_API_KEY", "OLLAMA_BASE_URL", "OLLAMA_MODEL", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN",
                 "CLOUDFLARE_MODEL", "CLOUDFLARE_GATEWAY_ID"):
        monkeypatch.delenv(name, raising=False)
