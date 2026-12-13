import pytest


@pytest.fixture(autouse=True)
def isolate_local_cloud_credentials(monkeypatch, tmp_path):
    """Tests never read or forward the person's real cloud credentials."""
    import tronclass.config
    import tronclass.connection_store
    import tronclass.i18n
    import tronclass.mcp_bridge
    from tronclass.mcp_server import create_server
    monkeypatch.setattr(tronclass.config, "SECRETS_PATH", tmp_path / "no-secrets.toml")
    monkeypatch.setattr(tronclass.connection_store, "CONNECTION_PATH", tmp_path / "remote-connection.dpapi")
    monkeypatch.setattr(tronclass.connection_store, "CLOUDFLARE_CONNECTION_PATH", tmp_path / "cloudflare-connection.dpapi", raising=False)
    monkeypatch.setattr(tronclass.i18n, "LANGUAGE_PATH", tmp_path / "ui-language.json", raising=False)
    monkeypatch.setenv("TRONCLASS_PLANNER_DB_PATH", str(tmp_path / "planner.db"))
    monkeypatch.setenv("TRONCLASS_CONVERSATIONS_DB_PATH", str(tmp_path / "conversations.db"))
    monkeypatch.setattr(tronclass.mcp_bridge, "server_target", create_server)
    # Older UI tests find widgets by their Chinese labels; English tests set "en" themselves.
    monkeypatch.setenv("TRONCLASS_UI_LANGUAGE", "zh")
    for name in ("LLM_PROVIDER", "LLM_MAX_TOKENS", "LLM_TIMEOUT_SECONDS", "OLLAMA_API_KEY", "OLLAMA_BASE_URL", "OLLAMA_MODEL", "CLOUDFLARE_ACCOUNT_ID", "CLOUDFLARE_API_TOKEN",
                 "CLOUDFLARE_MODEL", "CLOUDFLARE_WORKERS_MODEL", "CLOUDFLARE_WORKERS_THINKING", "CLOUDFLARE_GATEWAY_ID"):
        monkeypatch.delenv(name, raising=False)
    yield
    from tronclass.mcp_host import close_mcp_hosts
    close_mcp_hosts()


@pytest.fixture(autouse=True)
def approving_reviewer(request, monkeypatch):
    """Older tests script only the planner and answerer. Their reviewer agent approves, as a separate stub
    that does not touch the scripted model's request count. Tests marked review_agent run the real flow,
    where the test's own model also answers the reviewer requests."""
    if request.node.get_closest_marker('review_agent'):
        return
    import tronclass.review
    from tronclass.llm import Completion

    class Approve:
        def complete(self, messages, *, response_schema=None):
            return Completion('{"verdict": "approve", "issues": []}', 'reviewer-stub', {})
    monkeypatch.setattr(tronclass.review, 'reviewer_for', lambda client: Approve())
