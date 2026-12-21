"""ZeroTier exception guards; no real VPN, credentials or model requests."""
import errno
import io
import json
import os
import re
import socket
import threading
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.error import URLError
from urllib.parse import urlparse

import pytest

from tests.test_llm import model_server
from tronclass import config, llm
from tronclass.config import ROOT, Settings
from tronclass.export_privacy import connection_label, export_settings, redact_connection
from tronclass.llm import ModelError, OllamaClient, connection_hint, validate_ollama_connection


ZEROTIER_URL = "http://10.152.227.98:8080/v1"


@pytest.fixture
def zerotier_server(model_server, monkeypatch):
    url, state = model_server
    connections = []
    original_create_connection = socket.create_connection
    destination = (urlparse(url).hostname, urlparse(url).port)
    gateway = urlparse(ZEROTIER_URL)

    def create_connection(address, *args, **kwargs):
        connections.append(address)
        if address == (gateway.hostname, gateway.port):
            address = destination
        # Even a broken bypass must never reach the real VPN or an external host.
        assert address[0] == "127.0.0.1", "Unexpected non-loopback test connection"
        return original_create_connection(address, *args, **kwargs)

    monkeypatch.setattr(socket, "create_connection", create_connection)
    return url, state, connections


@pytest.fixture
def fake_proxy():
    requests = []

    class Handler(BaseHTTPRequestHandler):
        def respond(self):
            requests.append((self.command, self.path, dict(self.headers)))
            if self.command == "POST":
                self.rfile.read(int(self.headers["Content-Length"]))
            body = json.dumps({"data": [{"id": "fixture-model"}], "model": "fixture-model",
                               "choices": [{"message": {"content": "fake proxy answer"},
                                            "finish_reason": "stop"}]}).encode()
            self.send_response(502 if self.command == "CONNECT" else 200)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        do_GET = do_POST = do_CONNECT = respond

        def log_message(self, *_):
            pass

    server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        yield f"http://127.0.0.1:{server.server_port}", requests
    finally:
        server.shutdown()
        server.server_close()
        thread.join(timeout=2)


@pytest.fixture(params=["environment", "windows"])
def system_proxy(request, fake_proxy, monkeypatch):
    proxy_url, requests = fake_proxy
    for name in list(os.environ):
        if name.lower().endswith("_proxy"):
            monkeypatch.delenv(name)
    monkeypatch.delenv("REQUEST_METHOD", raising=False)
    monkeypatch.setenv("HTTP_PROXY", proxy_url)
    monkeypatch.setenv("HTTPS_PROXY", proxy_url)
    if request.param == "environment":
        getproxies = urllib.request.getproxies_environment
    else:
        # Stand in for Windows registry proxy discovery without reading user settings.
        getproxies = lambda: {"http": proxy_url, "https": proxy_url}
    monkeypatch.setattr(urllib.request, "getproxies", getproxies)
    monkeypatch.setattr(llm, "getproxies", getproxies)
    monkeypatch.setattr(urllib.request, "proxy_bypass", lambda host: False)
    monkeypatch.setattr(llm, "proxy_bypass", lambda host: False)
    return proxy_url, requests


def test_zerotier_url_is_developer_controlled(monkeypatch):
    monkeypatch.setenv("ZEROTIER_GATEWAY_URL", "http://untrusted.invalid/v1")
    assert config.ZEROTIER_GATEWAY_URL == ZEROTIER_URL
    validate_ollama_connection(ZEROTIER_URL, "fake-key")
    # Like REMOTE_OLLAMA_MODEL, changing the developer constant updates all consumers.
    changed = "http://192.0.2.25:18080/v1"
    monkeypatch.setattr(config, "ZEROTIER_GATEWAY_URL", changed)
    validate_ollama_connection(changed, "fake-key")
    with pytest.raises(ModelError, match="HTTPS"):
        validate_ollama_connection(ZEROTIER_URL, "fake-key")
    assert connection_label(changed) == "remote_zerotier"
    assert connection_label(ZEROTIER_URL) == "remote_http"
    assert "請確認 ZeroTier 已連線" in connection_hint(URLError("offline"), changed)


@pytest.mark.parametrize("suffix", ["", "/"])
def test_zerotier_accepts_api_key(suffix):
    validate_ollama_connection(ZEROTIER_URL + suffix, "fake-key")


@pytest.mark.parametrize("url", [
    "http://10.152.227.98:8081/v1", "http://10.152.227.98:80/v1", "http://10.152.227.98/v1",
    "http://10.152.227.99:8080/v1", "http://10.213.47.1:8080/v1",
    "http://10.213.47.2:8080/v1", "http://192.168.1.2:8080/v1", "http://zerotier.invalid:8080/v1",
    "http://10.152.227.98.evil.invalid:8080/v1", "http://remote.invalid/v1",
    "http://private-fixture.invalid/v1",
])
def test_other_http_origins_still_reject_api_key(url):
    with pytest.raises(ModelError, match="HTTPS"):
        validate_ollama_connection(url, "fake-key")
    assert connection_label(url) == "remote_http"


@pytest.mark.parametrize("url", [
    "http://user@10.152.227.98:8080/v1", "http://user:pass@10.152.227.98:8080/v1",
    ZEROTIER_URL + "?key=fake-key", ZEROTIER_URL + "#fragment",
    "http://10.152.227.98:8080/fake-key/v1", "http://10.152.227.98:8080/fake%2Dkey/v1",
    "http://10.152.227.98:8080", "http://10.152.227.98:bad/v1", "ftp://10.152.227.98:8080/v1",
])
def test_zerotier_preserves_url_rejections(url):
    with pytest.raises(ModelError) as error:
        validate_ollama_connection(url, "fake-key")
    assert "fake-key" not in str(error.value) and "10.152.227.98" not in str(error.value)


def test_zerotier_label_and_exports_do_not_include_address():
    for url in (ZEROTIER_URL, ZEROTIER_URL + "/"):
        assert connection_label(url) == "remote_zerotier"
        exported = json.dumps(export_settings(Settings(base_url=url)))
        assert "remote_zerotier" in exported and urlparse(url).hostname not in exported
    echoed = redact_connection({"message": ZEROTIER_URL + " fake-key"}, ZEROTIER_URL, "fake-key")
    assert "10.152.227.98" not in json.dumps(echoed) and "fake-key" not in json.dumps(echoed)
    assert connection_label(ZEROTIER_URL.replace("http:", "https:")) == "remote_https"


@pytest.mark.parametrize("failure", [
    TimeoutError("fake-key"), URLError(TimeoutError("fake-key")),
    URLError(ConnectionRefusedError("fake-key")), URLError("fake-key"),
    URLError(OSError(errno.ENETUNREACH, "fake-key")),
])
def test_zerotier_connection_failures_suggest_vpn_without_leaking_details(monkeypatch, failure):
    class Opener:
        def open(self, *args, **kwargs):
            raise failure

    monkeypatch.setattr(llm, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(llm, "getproxies", lambda: {"http": "http://private-proxy.invalid:7890"})
    monkeypatch.setattr(llm, "proxy_bypass", lambda host: False)
    assert "請確認 ZeroTier 已連線" in connection_hint(failure, ZEROTIER_URL)
    with pytest.raises(ModelError, match="請確認 ZeroTier 已連線") as error:
        OllamaClient(Settings(base_url=ZEROTIER_URL), api_key="fake-key").list_models()
    assert "fake-key" not in str(error.value) and "10.152.227.98" not in str(error.value)
    assert "private-proxy" not in str(error.value)


def test_remote_ui_uses_zerotier_for_planning_and_answering(monkeypatch):
    from tests.test_remote_ui import remote_app, widget

    requests = []

    class Opener:
        def open(self, request, **kwargs):
            requests.append(request)
            if request.data is None:
                body = {"data": [{"id": config.REMOTE_OLLAMA_MODEL}]}
            else:
                payload = json.loads(request.data)
                content = "fixture answer"
                if "查詢規劃器" in payload["messages"][0]["content"]:
                    content = json.dumps({"calls": [{"tool": "courses", "course_id": None}], "reply": ""})
                body = {"model": config.REMOTE_OLLAMA_MODEL,
                        "choices": [{"message": {"content": content}, "finish_reason": "stop"}]}
            return io.BytesIO(json.dumps(body).encode())

    def build_opener(*handlers):
        assert any(isinstance(handler, llm.NoRedirect) for handler in handlers)
        return Opener()

    monkeypatch.setattr(llm, "build_opener", build_opener)
    app = remote_app(ZEROTIER_URL)
    assert "ZeroTier" in widget(app, "text_input", "API base URL").proto.help
    assert requests == []
    widget(app, "button", "檢查連線").click().run()
    assert app.session_state["ollama_connected"]
    app.chat_input[0].set_value("請介紹我的課程特色").run()
    assert not app.exception and not app.error
    assert [request.full_url for request in requests] == [ZEROTIER_URL + "/models", ZEROTIER_URL + "/chat/completions",
                                                        ZEROTIER_URL + "/chat/completions"]
    assert all(request.get_header("Authorization") == "Bearer fake-session-a" for request in requests)
    for request in requests[1:]:
        payload = json.loads(request.data)
        assert payload["model"] == config.REMOTE_OLLAMA_MODEL and payload["stream"] is False
    assert app.session_state["messages"][-1]["content"] == "fixture answer"
    assert app.session_state["records"][-1]["result"]["tool_calls"] == [{"tool": "courses", "course_id": None}]
    exported = json.dumps(app.session_state["records"])
    assert "remote_zerotier" in exported and "10.152.227.98" not in exported and "fake-session-a" not in exported


def test_shared_api_launcher_no_longer_starts_cloudflared_or_writes_endpoint():
    script = (ROOT / "tools" / "Start-SharedOllamaApi.ps1").read_text(encoding="utf-8")
    # Compatibility parameters remain accepted, with no references in the script body.
    assert len(re.findall(r"\$CloudflaredPath\b", script, re.IGNORECASE)) == 1
    assert len(re.findall(r"\$LocalOnly\b", script, re.IGNORECASE)) == 1
    assert "cloudflared.exe" not in script.lower() and "trycloudflare" not in script.lower()
    assert "endpoint.txt" not in script and "tunnel.err.log" not in script
    assert "'--host','127.0.0.1'" in script
    assert "Gateway is not restricted to loopback." in script
    assert "Gateway accepted an unauthenticated request." in script and "-ne 401" in script


@pytest.mark.parametrize("key", ["10.152.227.98", "8080", "fake key", "fake\nkey", "假金鑰"])
def test_zerotier_preserves_api_key_format_and_url_key_rejections(key):
    with pytest.raises(ModelError):
        validate_ollama_connection(ZEROTIER_URL, key)


def test_zerotier_redirect_is_not_followed_or_forwarded(zerotier_server, monkeypatch):
    _, state, connections = zerotier_server
    state["status"] = 302
    monkeypatch.setattr(urllib.request, "getproxies", dict)
    with pytest.raises(ModelError, match="302.*重新導向"):
        OllamaClient(Settings(base_url=ZEROTIER_URL), api_key="fake-key").list_models()
    assert state["requests"] == [("/v1/models", None)]
    assert connections == [("10.152.227.98", 8080)]
    assert state["headers"][0]["Authorization"] == "Bearer fake-key"


def test_zerotier_list_and_complete_bypass_all_system_proxies(zerotier_server, system_proxy):
    _, state, connections = zerotier_server
    _, proxy_requests = system_proxy
    client = OllamaClient(Settings(base_url=ZEROTIER_URL, model="fixture-model"), api_key="fake-key")
    assert client.list_models() == ["fixture-model"]
    result = client.complete([{"role": "user", "content": "fixture question"}])
    assert proxy_requests == []
    assert result.text == "測試回答"
    assert [path for path, _ in state["requests"]] == ["/v1/models", "/v1/chat/completions"]
    assert connections == [("10.152.227.98", 8080)] * 2
    assert all(headers["Authorization"] == "Bearer fake-key" for headers in state["headers"])
    assert state["requests"][-1][1]["stream"] is False


def test_https_remote_still_uses_system_proxy(zerotier_server, system_proxy):
    _, state, _ = zerotier_server
    proxy_url, proxy_requests = system_proxy
    client = OllamaClient(Settings(base_url="https://remote-fixture.invalid/v1"), api_key="fake-key")
    # The fake proxy rejects CONNECT before TLS; no external HTTPS server is contacted.
    with pytest.raises(ModelError, match="代理") as error:
        client.list_models()
    assert [(method, path) for method, path, _ in proxy_requests] == [("CONNECT", "remote-fixture.invalid:443")]
    assert state["requests"] == []
    assert all(value not in str(error.value) for value in ("remote-fixture.invalid", "fake-key", proxy_url))


def test_localhost_keeps_system_proxy_behavior(zerotier_server, system_proxy):
    url, state, _ = zerotier_server
    _, proxy_requests = system_proxy
    assert OllamaClient(Settings(base_url=url), api_key="fake-key").list_models() == ["fixture-model"]
    assert [(method, path) for method, path, _ in proxy_requests] == [("GET", url + "/models")]
    assert proxy_requests[0][2]["Authorization"] == "Bearer fake-key"
    assert state["requests"] == []


def test_cloudflare_keeps_system_proxy_behavior(zerotier_server, system_proxy, monkeypatch):
    _, state, _ = zerotier_server
    proxy_url, proxy_requests = system_proxy
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fake-cloudflare-key")
    client = llm.CloudflareClaudeClient(Settings(provider="cloudflare", model="anthropic/fixture"))
    with pytest.raises(ModelError, match="無法連線 Cloudflare") as error:
        client.check_credentials()
    assert [(method, path) for method, path, _ in proxy_requests] == [("CONNECT", "api.cloudflare.com:443")]
    assert state["requests"] == []
    assert all(value not in str(error.value) for value in ("api.cloudflare.com", "fake-cloudflare-key", proxy_url))
