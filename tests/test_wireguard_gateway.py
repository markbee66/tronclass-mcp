"""WireGuard exception guards; no real VPN, credentials or model requests."""
import errno
import io
import json
import re
from urllib.error import URLError
from urllib.parse import urlparse

import pytest

from tests.test_llm import model_server
from tronclass import config, llm
from tronclass.config import ROOT, Settings
from tronclass.export_privacy import connection_label, export_settings, redact_connection
from tronclass.llm import ModelError, OllamaClient, connection_hint, validate_ollama_connection


WIREGUARD_URL = "http://10.213.47.1:8080/v1"


def test_wireguard_url_is_developer_controlled(monkeypatch):
    monkeypatch.setenv("WIREGUARD_GATEWAY_URL", "http://untrusted.invalid/v1")
    assert config.WIREGUARD_GATEWAY_URL == WIREGUARD_URL
    validate_ollama_connection(WIREGUARD_URL, "fake-key")
    # Like REMOTE_OLLAMA_MODEL, changing the developer constant updates all consumers.
    changed = "http://192.0.2.25:18080/v1"
    monkeypatch.setattr(config, "WIREGUARD_GATEWAY_URL", changed)
    validate_ollama_connection(changed, "fake-key")
    with pytest.raises(ModelError, match="HTTPS"):
        validate_ollama_connection(WIREGUARD_URL, "fake-key")
    assert connection_label(changed) == "remote_wireguard"
    assert connection_label(WIREGUARD_URL) == "remote_http"
    assert "請確認 WireGuard 已連線" in connection_hint(URLError("offline"), changed)


@pytest.mark.parametrize("suffix", ["", "/"])
def test_wireguard_accepts_api_key(suffix):
    validate_ollama_connection(WIREGUARD_URL + suffix, "fake-key")


@pytest.mark.parametrize("url", [
    "http://10.213.47.1:8081/v1", "http://10.213.47.1:80/v1", "http://10.213.47.1/v1",
    "http://10.213.47.2:8080/v1", "http://192.168.1.2:8080/v1", "http://wireguard.invalid:8080/v1",
    "http://10.213.47.1.evil.invalid:8080/v1", "http://remote.invalid/v1",
    "http://private-fixture.invalid/v1",
])
def test_other_http_origins_still_reject_api_key(url):
    with pytest.raises(ModelError, match="HTTPS"):
        validate_ollama_connection(url, "fake-key")
    assert connection_label(url) == "remote_http"


@pytest.mark.parametrize("url", [
    "http://user@10.213.47.1:8080/v1", "http://user:pass@10.213.47.1:8080/v1",
    WIREGUARD_URL + "?key=fake-key", WIREGUARD_URL + "#fragment",
    "http://10.213.47.1:8080/fake-key/v1", "http://10.213.47.1:8080/fake%2Dkey/v1",
    "http://10.213.47.1:8080", "http://10.213.47.1:bad/v1", "ftp://10.213.47.1:8080/v1",
])
def test_wireguard_preserves_url_rejections(url):
    with pytest.raises(ModelError) as error:
        validate_ollama_connection(url, "fake-key")
    assert "fake-key" not in str(error.value) and "10.213.47.1" not in str(error.value)


def test_wireguard_label_and_exports_do_not_include_address():
    for url in (WIREGUARD_URL, WIREGUARD_URL + "/"):
        assert connection_label(url) == "remote_wireguard"
        exported = json.dumps(export_settings(Settings(base_url=url)))
        assert "remote_wireguard" in exported and urlparse(url).hostname not in exported
    echoed = redact_connection({"message": WIREGUARD_URL + " fake-key"}, WIREGUARD_URL, "fake-key")
    assert "10.213.47.1" not in json.dumps(echoed) and "fake-key" not in json.dumps(echoed)
    assert connection_label(WIREGUARD_URL.replace("http:", "https:")) == "remote_https"


@pytest.mark.parametrize("failure", [
    TimeoutError("fake-key"), URLError(TimeoutError("fake-key")),
    URLError(ConnectionRefusedError("fake-key")), URLError("fake-key"),
    URLError(OSError(errno.ENETUNREACH, "fake-key")),
])
def test_wireguard_connection_failures_suggest_vpn_without_leaking_details(monkeypatch, failure):
    class Opener:
        def open(self, *args, **kwargs):
            raise failure

    monkeypatch.setattr(llm, "build_opener", lambda *args: Opener())
    monkeypatch.setattr(llm, "getproxies", lambda: {"http": "http://private-proxy.invalid:7890"})
    monkeypatch.setattr(llm, "proxy_bypass", lambda host: False)
    assert "請確認 WireGuard 已連線" in connection_hint(failure, WIREGUARD_URL)
    with pytest.raises(ModelError, match="請確認 WireGuard 已連線") as error:
        OllamaClient(Settings(base_url=WIREGUARD_URL), api_key="fake-key").list_models()
    assert "fake-key" not in str(error.value) and "10.213.47.1" not in str(error.value)
    assert "private-proxy" not in str(error.value)


def test_remote_ui_uses_wireguard_for_check_and_chat_without_extra_requests(monkeypatch):
    from tests.test_remote_ui import remote_app, widget

    requests = []

    class Opener:
        def open(self, request, **kwargs):
            requests.append(request)
            if request.data is None:
                body = {"data": [{"id": config.REMOTE_OLLAMA_MODEL}]}
            else:
                body = {"model": config.REMOTE_OLLAMA_MODEL,
                        "choices": [{"message": {"content": "fixture answer"}, "finish_reason": "stop"}]}
            return io.BytesIO(json.dumps(body).encode())

    def build_opener(*handlers):
        assert any(isinstance(handler, llm.NoRedirect) for handler in handlers)
        return Opener()

    monkeypatch.setattr(llm, "build_opener", build_opener)
    app = remote_app(WIREGUARD_URL)
    assert "WireGuard" in widget(app, "text_input", "API base URL").proto.help
    assert requests == []
    widget(app, "button", "檢查連線").click().run()
    assert app.session_state["ollama_connected"]
    app.chat_input[0].set_value("課程有哪些？").run()
    assert not app.exception and not app.error
    assert [request.full_url for request in requests] == [WIREGUARD_URL + "/models", WIREGUARD_URL + "/chat/completions"]
    assert all(request.get_header("Authorization") == "Bearer fake-session-a" for request in requests)
    payload = json.loads(requests[-1].data)
    assert payload["model"] == config.REMOTE_OLLAMA_MODEL and payload["stream"] is False
    exported = json.dumps(app.session_state["records"])
    assert "remote_wireguard" in exported and "10.213.47.1" not in exported and "fake-session-a" not in exported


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


@pytest.mark.parametrize("key", ["10.213.47.1", "8080", "fake key", "fake\nkey", "假金鑰"])
def test_wireguard_preserves_api_key_format_and_url_key_rejections(key):
    with pytest.raises(ModelError):
        validate_ollama_connection(WIREGUARD_URL, key)


def test_wireguard_redirect_is_not_followed_or_forwarded(model_server, monkeypatch):
    import urllib.request

    url, state = model_server
    state["status"] = 302
    original_build_opener = llm.build_opener
    # Send the simulated VPN request through a loopback-only fake HTTP proxy.
    monkeypatch.setattr(urllib.request, "proxy_bypass", lambda host: False)
    monkeypatch.setattr(llm, "build_opener", lambda *handlers: original_build_opener(
        urllib.request.ProxyHandler({"http": url.removesuffix("/v1")}), *handlers))
    with pytest.raises(ModelError, match="302.*重新導向"):
        OllamaClient(Settings(base_url=WIREGUARD_URL), api_key="fake-key").list_models()
    assert state["requests"] == [(WIREGUARD_URL + "/models", None)]
    assert state["headers"][0]["Authorization"] == "Bearer fake-key"
