import json

import pytest
from streamlit.testing.v1 import AppTest

from tests.test_llm import model_server  # noqa: F401
from tronclass.config import ROOT, Settings


@pytest.mark.parametrize("level", ["low", "medium", "xhigh"])
def test_sidebar_levels_reach_both_model_stages_without_restarting_mcp(model_server, monkeypatch, level):
    url, state = model_server
    monkeypatch.setenv("OLLAMA_MODEL", "fixture-model")
    monkeypatch.setenv("OLLAMA_BASE_URL", url)
    state["body"]["choices"][0]["message"]["content"] = json.dumps({
        "calls": [{"tool": "announcements", "course_id": "C02"}], "reply": ""})
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    choice = app.selectbox(key="thinking_ollama")
    assert choice.options == ["模型預設", "關閉（非思考）", "低（low）", "中（medium）", "最高（xhigh）"]
    assert choice.value == "default"
    host = app.session_state["_mcp_host"]
    app.checkbox(key="manual_thinking_override").check().run()
    app.selectbox(key="thinking_ollama").select(level).run()
    app.chat_input[0].set_value("統計學的更正公告是什麼？").run()
    assert not app.exception and not app.error
    payloads = [body for _, body in state["requests"] if body is not None]
    assert len(payloads) == 2
    assert all(body["reasoning_effort"] == level for body in payloads)
    assert all(body["stream"] is False and body["seed"] == 42 and body["temperature"] == 0 for body in payloads)
    assert all(not {"think", "enable_thinking", "chat_template_kwargs", "max_tokens", "preserve_thinking"} & body.keys() for body in payloads)
    assert app.session_state["records"][-1]["result"]["metadata"]["thinking"] == level
    assert app.session_state["_mcp_host"] is host


@pytest.mark.parametrize("legacy_state", [False, True])
def test_old_on_setting_appears_as_medium_in_sidebar(monkeypatch, legacy_state):
    monkeypatch.setenv("OLLAMA_THINKING", "on")
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20)
    if legacy_state:
        app.session_state["thinking_ollama"] = "on"
    app.run()
    assert not app.exception and not app.error
    assert app.selectbox(key="thinking_ollama").value == "medium"
    assert Settings.from_env(provider="ollama").thinking == "on"  # Existing CLI alias remains valid.


@pytest.mark.parametrize("level", ["low", "medium", "xhigh"])
def test_levels_are_available_from_environment_but_remain_ollama_only(monkeypatch, level):
    monkeypatch.setenv("OLLAMA_THINKING", level)
    assert Settings.from_env(provider="ollama").thinking == level
    assert Settings.from_env(provider="cloudflare").thinking == "default"
    with pytest.raises(ValueError):
        Settings(provider="cloudflare", base_url="", model="anthropic/fixture", thinking=level)


@pytest.mark.parametrize("unsupported", ["high", "minimal"])
def test_unlisted_levels_are_rejected(unsupported):
    with pytest.raises(ValueError):
        Settings(thinking=unsupported)
