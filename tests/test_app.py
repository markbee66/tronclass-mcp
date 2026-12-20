from streamlit.testing.v1 import AppTest

from tronclass.config import ROOT
from tronclass.contracts import AnswerResult


def test_chat_and_data_ui_share_backend_and_show_verification_state(monkeypatch):
    import tronclass.factory
    requests = []

    class Backend:
        def answer(self, request, progress=None):
            requests.append(request)
            return AnswerResult("介面測試回答", "fixture", 0.01, "data-hash", "prompt-hash")

    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    monkeypatch.setattr(tronclass.factory, "create_backend", lambda settings, **kwargs: Backend())
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    assert not app.exception
    # Header first (240 open minutes vs 120 registered; P02, P03, P06 lack time; 120-minute gap), then tabs in
    # display order: data counts, then the planner's workload analysis to 11/7 (remaining, needed incl.
    # prerequisites, free time, gap).
    assert [metric.value for metric in app.metric] == [
        "4 小時 0 分", "2 小時 0 分", "4 小時 0 分", "3", "2 小時 0 分", "4", "10", "14",
        "4 小時 0 分", "4 小時 0 分", "2 小時 0 分", "2 小時 0 分"]
    app.chat_input[0].set_value("資料結構作業三何時截止？").run()
    assert not app.exception
    assert len(requests) == 1 and requests[0].history == []
    assert app.session_state["messages"][-1]["content"] == "介面測試回答"
    assert any("未驗證" in item.value for item in app.caption)
    next(widget for widget in app.selectbox if widget.label == "資料類別").select("公告").run()
    assert not app.exception
    assert any("更正" in expander.label for expander in app.expander)
    next(widget for widget in app.selectbox if widget.label == "課程篩選").select("C02").run()
    assert not app.exception
    assert all("資料結構" not in expander.label for expander in app.expander)


def test_missing_model_still_allows_data_browsing(monkeypatch):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    assert not app.exception
    assert not app.chat_input[0].disabled
    assert len(app.tabs[1].get("dataframe")) == 1


def test_switching_to_cloudflare_keeps_data_available_and_preserves_chat(monkeypatch):
    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    app.session_state["messages"] = [{"role": "assistant", "content": "先前本機模型回答"}]
    app.selectbox(key="model_provider").select("cloudflare").run()
    assert not app.exception
    assert app.session_state["messages"] == [{"role": "assistant", "content": "先前本機模型回答"}]
    assert not app.chat_input[0].disabled  # Only local direct lookups are available without credentials.
    assert len(app.tabs[1].get("dataframe")) == 1


def test_scroll_runs_on_submit_and_after_each_successful_answer(monkeypatch):
    import streamlit as st
    import tronclass.factory
    html_calls = []

    class Backend:
        def answer(self, request, progress=None):
            assert html_calls and 'data-chat-scroll="waiting-' in html_calls[-1][0]
            return AnswerResult("untrusted <script>answer</script>", "fixture", 0.01, "data-hash", "prompt-hash")

    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    monkeypatch.setattr(tronclass.factory, "create_backend", lambda settings, **kwargs: Backend())
    monkeypatch.setattr(st, "html", lambda body, **kwargs: html_calls.append((body, kwargs)))
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    assert not html_calls
    app.chat_input[0].set_value("first question").run()
    assert not app.exception and len(html_calls) == 2
    assert all(kwargs["unsafe_allow_javascript"] for _, kwargs in html_calls)
    assert all("untrusted" not in body for body, _ in html_calls)
    assert 'data-chat-scroll="answer-' in html_calls[1][0]
    app.run()
    assert len(html_calls) == 2
    app.chat_input[0].set_value("second question").run()
    assert not app.exception and len(html_calls) == 4
    assert html_calls[0][0] != html_calls[2][0]
    next(item for item in app.button if item.label == "清除對話").click().run()
    assert len(html_calls) == 4 and not app.chat_message


def test_failed_answer_and_retry_both_scroll_on_submit(monkeypatch):
    import streamlit as st
    import tronclass.factory
    from tronclass.llm import ModelError
    html_calls = []
    fail = [True]

    class Backend:
        def answer(self, request, progress=None):
            if fail[0]:
                raise ModelError("fixture failure")
            return AnswerResult("retry answer", "fixture", 0.01, "data-hash", "prompt-hash")

    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    monkeypatch.setattr(tronclass.factory, "create_backend", lambda settings, **kwargs: Backend())
    monkeypatch.setattr(st, "html", lambda body, **kwargs: html_calls.append(body))
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    app.chat_input[0].set_value("fixture question").run()
    assert app.error and len(html_calls) == 1
    assert 'data-chat-scroll="waiting-' in html_calls[0]
    app.run()
    assert len(html_calls) == 1
    fail[0] = False
    next(item for item in app.button if item.label == "重新送出上一題").click().run()
    assert not app.exception and len(html_calls) == 3
    assert 'data-chat-scroll="waiting-' in html_calls[1]
    assert 'data-chat-scroll="answer-' in html_calls[2]
