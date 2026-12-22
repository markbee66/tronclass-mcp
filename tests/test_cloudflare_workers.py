"""Workers AI integration uses fake tokens and a loopback server only."""
import json

import pytest
from streamlit.testing.v1 import AppTest

from tests.test_llm import model_server
from tronclass.config import ROOT, Settings
from tronclass.llm import ModelError, create_model_client


MODEL = "@cf/qwen/qwen3.8-27b"


def worker_settings(url, **kwargs):
    return Settings(provider="cloudflare_workers", base_url=url, model=MODEL, **kwargs)


def test_workers_settings_reuse_cloudflare_credentials_but_keep_separate_model(monkeypatch):
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a" * 32)
    monkeypatch.setenv("CLOUDFLARE_MODEL", "anthropic/claude-haiku-4.5")
    monkeypatch.setenv("CLOUDFLARE_GATEWAY_ID", "paid-gateway-must-not-be-used")
    settings = Settings.from_env(provider="cloudflare_workers")
    assert settings.model == MODEL
    assert settings.base_url == "https://api.cloudflare.com/client/v4/accounts/" + "a" * 32 + "/ai"
    assert settings.cloudflare_gateway_id == ""
    assert settings.max_tokens is None
    assert settings.thinking == "default"
    assert settings.timeout_seconds == 600
    assert Settings.from_env(provider="ollama").timeout_seconds == 180
    assert Settings.from_env(provider="cloudflare").timeout_seconds == 180
    monkeypatch.setenv("LLM_TIMEOUT_SECONDS", "240")
    assert Settings.from_env(provider="cloudflare_workers").timeout_seconds == 240
    assert Settings.from_env(provider="cloudflare").model == "anthropic/claude-haiku-4.5"


@pytest.mark.parametrize("host", ["https://example.com/ai", "http://api.cloudflare.com/ai"])
def test_workers_reject_unsafe_hosts(host):
    with pytest.raises(ValueError):
        worker_settings(host)


@pytest.mark.parametrize("model", ["anthropic/claude-haiku-4.5", "@cf/moonshotai/kimi-k2.6", "@cf/../../escape"])
def test_workers_free_option_rejects_paid_or_unreviewed_models(model):
    with pytest.raises(ValueError):
        Settings(provider="cloudflare_workers", model=model)


def test_native_workers_request_schema_and_response_privacy(model_server, monkeypatch):
    url, state = model_server
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fake-config-token")
    state["body"] = {"success": True, "result": {
        "model": MODEL, "choices": [{"message": {"content": "answer fake-web-token " + url, "reasoning_content": "hidden"},
                                     "finish_reason": "stop"}], "usage": {"prompt_tokens": 4, "completion_tokens": 2}}}
    client = create_model_client(worker_settings(url), api_key="fake-web-token")
    schema = {"type": "object", "properties": {"answer": {"type": "string"}}}
    messages = [{"role": "system", "content": "course data"}, {"role": "user", "content": "question"}]
    result = client.complete(messages, response_schema=schema)
    path, payload = state["requests"][0]
    assert path == "/v1/run/" + MODEL
    assert payload["messages"] == messages and payload["stream"] is False
    assert payload["options"] == {"rejectIfBusy": True}
    assert payload["response_format"]["type"] == "json_schema"
    assert payload["response_format"]["json_schema"]["schema"] == schema
    assert not {"max_tokens", "max_completion_tokens", "seed", "thinking", "reasoning_effort"} & payload.keys()
    headers = {k.lower(): v for k, v in state["headers"][0].items()}
    assert headers["authorization"] == "Bearer fake-web-token"
    assert not any(k.startswith("cf-aig-") for k in headers)
    assert "fake-web-token" not in repr(result) and url not in repr(result)
    assert "hidden" not in repr(result)
    assert result.metadata["reasoning_characters"] == 6
    assert result.metadata["usage"]["prompt_tokens"] == 4


@pytest.mark.parametrize("response", ["text answer", {"calls": [], "reply": "structured answer"}])
def test_workers_native_response_field_and_explicit_budget(model_server, response):
    url, state = model_server
    state["body"] = {"success": True, "result": {"response": response}}
    result = create_model_client(worker_settings(url, max_tokens=9000), api_key="fake-token").complete([])
    assert result.text == (response if isinstance(response, str) else json.dumps(response, ensure_ascii=False))
    assert state["requests"][0][1]["max_completion_tokens"] == 9000
    assert result.metadata["finish_reason"] is None
    assert result.metadata["usage"] is None


@pytest.mark.parametrize("body", [{"success": False, "errors": [{"message": "fake-token"}]},
                                 {"success": True, "result": {}}, {"success": True, "result": []}])
def test_workers_bad_responses_do_not_retry_or_echo_errors(model_server, body):
    url, state = model_server
    state["body"] = body
    with pytest.raises(ModelError) as error:
        create_model_client(worker_settings(url), api_key="fake-token").complete([])
    assert "fake-token" not in str(error.value)
    assert len(state["requests"]) == 1


@pytest.mark.parametrize("status", [403, 429, 302])
def test_workers_quota_or_access_errors_never_retry_or_fall_back_to_paid(model_server, status):
    url, state = model_server
    state["status"] = status
    with pytest.raises(ModelError, match=str(status)):
        create_model_client(worker_settings(url), api_key="fake-token").complete([])
    assert [path for path, _ in state["requests"]] == ["/v1/run/" + MODEL]


@pytest.mark.parametrize("code, expected", [(3036, "免費額度已用完"), (3040, "容量已滿")])
def test_workers_quota_and_capacity_are_distinguished_without_echoing_response(model_server, code, expected):
    url, state = model_server
    state["status"] = 429
    state["body"] = {"success": False, "errors": [{"code": code, "message": "fake-token " + url}]}
    with pytest.raises(ModelError, match=expected) as error:
        create_model_client(worker_settings(url), api_key="fake-token").complete([])
    assert "fake-token" not in str(error.value) and url not in str(error.value)
    assert len(state["requests"]) == 1


@pytest.mark.parametrize("wrapped", [False, True])
def test_workers_client_timeout_reports_effective_limit_without_retry(monkeypatch, wrapped):
    import socket
    import traceback
    from urllib.error import URLError
    import tronclass.llm
    calls = []

    class Opener:
        def open(self, request, timeout):
            calls.append(timeout)
            failure = socket.timeout("fake-token private-fixture.invalid")
            raise URLError(failure) if wrapped else failure

    monkeypatch.setattr(tronclass.llm, "build_opener", lambda *args: Opener())
    settings = worker_settings("https://api.cloudflare.com/client/v4/accounts/" + "a" * 32 + "/ai", timeout_seconds=720)
    client = create_model_client(settings, api_key="fake-token")
    with pytest.raises(ModelError, match="720") as error:
        client.complete([])
    assert calls == [720]
    rendered = "".join(traceback.format_exception(error.value))
    assert "fake-token" not in rendered and "private-fixture" not in rendered
    calls.clear()
    with pytest.raises(ModelError, match="憑證檢查逾時"):
        client.check_credentials()
    assert calls == [10]


@pytest.mark.parametrize("mode", ["default", "low", "medium", "xhigh"])
def test_workers_qwen_effort_is_explicit_and_glm_rejects_effort(model_server, mode):
    url, state = model_server
    state["body"] = {"success": True, "result": {"response": "answer"}}
    create_model_client(worker_settings(url, thinking=mode), api_key="fake-token").complete([])
    payload = state["requests"][0][1]
    assert ("reasoning_effort" in payload) is (mode != "default")
    if mode != "default":
        assert payload["reasoning_effort"] == mode
        with pytest.raises(ValueError):
            Settings(provider="cloudflare_workers", model="@cf/zai-org/glm-4.7-flash", thinking=mode)


def test_workers_effort_control_is_qwen_only_and_keeps_model_default():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    app.selectbox(key="model_provider").select("cloudflare_workers").run()
    assert app.selectbox(key="thinking_cloudflare_workers").value == "default"
    app.checkbox(key="manual_thinking_override").check().run()
    app.selectbox(key="thinking_cloudflare_workers").select("off").run()
    assert app.selectbox(key="thinking_cloudflare_workers").value == "off"
    app.selectbox(key="thinking_cloudflare_workers").select("medium").run()
    app.selectbox(key="model_name_cloudflare_workers").select("@cf/zai-org/glm-4.7-flash").run()
    assert not app.exception and not app.error
    assert not any(item.key == "thinking_cloudflare_workers" for item in app.selectbox)
    assert app.selectbox(key="thinking_cloudflare_workers_glm").value == "default"
    app.checkbox(key="manual_thinking_override").check().run()
    app.selectbox(key="thinking_cloudflare_workers_glm").select("off").run()
    assert not app.exception and not app.error


@pytest.mark.parametrize("mode", ["default", "on", "off"])
def test_workers_glm_thinking_switch_uses_documented_native_parameter(model_server, mode):
    url, state = model_server
    state["body"] = {"success": True, "result": {"response": "answer"}}
    settings = Settings(provider="cloudflare_workers", base_url=url, model="@cf/zai-org/glm-4.7-flash", thinking=mode)
    create_model_client(settings, api_key="fake-token").complete([])
    payload = state["requests"][0][1]
    assert "reasoning_effort" not in payload
    if mode == "default":
        assert "chat_template_kwargs" not in payload
    else:
        assert payload["chat_template_kwargs"] == {"enable_thinking": mode == "on"}


@pytest.mark.parametrize("thinking", ["default", "off"])
def test_workers_web_timeout_control_reaches_glm_request(model_server, monkeypatch, thinking):
    import tronclass.llm
    url, state = model_server
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a" * 32)
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fake-token")
    original = tronclass.llm.HttpModelClient._request

    def local_request(self, path, payload=None, timeout=None, headers=None, base_url=None):
        assert self.settings.model == "@cf/zai-org/glm-4.7-flash"
        assert self.settings.timeout_seconds == 720
        assert not {"thinking", "reasoning_effort", "max_tokens", "max_completion_tokens"} & payload.keys()
        if thinking == "off":
            assert payload["chat_template_kwargs"] == {"enable_thinking": False}
        else:
            assert "chat_template_kwargs" not in payload
        return original(self, path, payload, timeout, headers, base_url=url)

    monkeypatch.setattr(tronclass.llm.HttpModelClient, "_request", local_request)
    state["body"] = {"success": True, "result": {"response": {"calls": [], "reply": "GLM 回答"}}}
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    app.selectbox(key="model_provider").select("cloudflare_workers").run()
    field = app.number_input(key="timeout_cloudflare_workers")
    assert field.value == 600
    field.set_value(720.0).run()
    app.selectbox(key="model_name_cloudflare_workers").select("@cf/zai-org/glm-4.7-flash").run()
    app.checkbox(key="manual_thinking_override").check().run()
    app.selectbox(key="thinking_cloudflare_workers_glm").select(thinking).run()
    app.chat_input[0].set_value("test").run()
    assert not app.exception and not app.error
    assert app.session_state["messages"][-1]["content"] == "GLM 回答"
    assert state["requests"][0][1]["options"] == {"rejectIfBusy": True}


def test_workers_web_option_uses_native_path_and_preserves_token_when_switching(model_server, monkeypatch):
    import tronclass.llm
    url, state = model_server
    monkeypatch.setenv("CLOUDFLARE_ACCOUNT_ID", "a" * 32)
    original = tronclass.llm.HttpModelClient._request

    def local_request(self, path, payload=None, timeout=None, headers=None, base_url=None):
        assert self.settings.provider == "cloudflare_workers"
        assert self.settings.base_url.endswith("/ai")
        return original(self, path, payload, timeout, headers, base_url=url)

    monkeypatch.setattr(tronclass.llm.HttpModelClient, "_request", local_request)
    state["body"] = {"success": True, "result": {"response": {"calls": [], "reply": "Workers AI 回答"}}}
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    app.selectbox(key="model_provider").select("cloudflare").run()
    app.text_input(key="cloudflare_api_token").set_value("fake-web-token").run()
    app.selectbox(key="model_provider").select("cloudflare_workers").run()
    assert not app.exception and not app.error
    assert app.text_input(key="cloudflare_api_token").value == "fake-web-token"
    assert app.selectbox(key="model_name_cloudflare_workers").value == MODEL
    assert not any(item.label == "模型服務網址" for item in app.text_input)
    assert any("10,000" in item.value and "Paid" in item.value for item in app.caption)
    next(item for item in app.button if item.label == "檢查憑證").click().run()
    app.chat_input[0].set_value("test").run()
    assert not app.exception and not app.error
    assert app.session_state["messages"][-1]["content"] == "Workers AI 回答"
    assert [p for p, _ in state["requests"]] == ["/v1/user/tokens/verify", "/v1/run/" + MODEL]
    assert state["headers"][-1]["Authorization"] == "Bearer fake-web-token"
    assert "fake-web-token" not in json.dumps(app.session_state["records"])
