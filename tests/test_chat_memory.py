import json
import os

import pytest
from streamlit.testing.v1 import AppTest

from tronclass.config import ROOT, Settings
from tronclass.contracts import AnswerRequest, AnswerResult
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError


def button(app, label):
    return next(item for item in app.button if item.label == label)


def test_rooms_survive_settings_planner_and_new_page_with_separate_histories(monkeypatch):
    import tronclass.factory
    requests = []

    class Backend:
        def answer(self, request, progress=None):
            requests.append(request)
            return AnswerResult("回答 " + request.question, "fixture", 0.01, "d", "p",
                                focus=FOCUS if request.question == "作業二" or request.focus else {})

    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    monkeypatch.setattr(tronclass.factory, "create_backend", lambda *a, **kw: Backend())
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    first = app.session_state["chat_room"]
    app.chat_input[0].set_value("作業二").run()
    app.checkbox(key="manual_thinking_override").check().run()
    app.selectbox(key="thinking_ollama").select("low").run()
    app.text_input(key="task_title").set_value("新增後保留對話")
    button(app, "新增待辦").click().run()
    assert len(app.session_state["messages"]) == 2
    button(app, "新增聊天室").click().run()
    second = app.session_state["chat_room"]
    assert first != second and not app.session_state["messages"]
    app.chat_input[0].set_value("另一串").run()
    assert not app.exception
    assert app.session_state["chat_room"] == second
    assert len(requests) == 2
    assert requests[-1].history == []
    app.selectbox(key="chat_room").select(first).run()
    app.text_input(key="chat_name_" + first).set_value("作業成績")
    button(app, "儲存聊天室名稱").click().run()
    app.chat_input[0].set_value("查成績").run()
    assert [m["content"] for m in requests[-1].history] == ["作業二", "回答 作業二"]
    assert requests[-1].focus == FOCUS
    restored = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    assert not restored.exception
    assert restored.session_state["chat_room"] == first
    assert next(box for box in restored.selectbox if box.key == "chat_room").options.count("作業成績") == 1
    assert len(restored.session_state["messages"]) == 4
    assert restored.session_state["dialogue_focus"] == FOCUS
    restored.selectbox(key="chat_room").select(second).run()
    assert [m["content"] for m in restored.session_state["messages"]] == ["另一串", "回答 另一串"]
    button(restored, "刪除聊天室").click().run()
    button(restored, "確認刪除聊天室").click().run()
    assert restored.session_state["chat_room"] == first
    assert len(restored.session_state["messages"]) == 4


FOCUS = {"candidates": [
    {"type": "assignment", "course_id": "C01", "entity_id": "C01-HW2"},
    {"type": "assignment", "course_id": "C02", "entity_id": "C02-HW2"}], "confirmed": False}


def test_follow_up_receives_validated_candidates_in_both_model_stages_and_can_change_topic():
    requests = []
    outputs = iter([
        {"calls": [], "reply": "資料結構或統計學？", "focus_action": "replace", "focus": FOCUS},
        {"calls": [{"tool": "submissions", "course_id": None}], "reply": "", "focus_action": "retain", "focus": FOCUS},
        "作業二：資料結構未公布、統計學 85 分。",
        {"calls": [], "reply": "改談新話題。", "focus_action": "clear", "focus": {"candidates": [], "confirmed": False}},
    ])

    class Model:
        def complete(self, messages, *, response_schema=None):
            requests.append(messages)
            value = next(outputs)
            return Completion(json.dumps(value, ensure_ascii=False) if isinstance(value, dict) else value, "fixture", {})

    settings = Settings()
    backend = create_backend(settings, client=Model())
    first = backend.answer(AnswerRequest("作業二", settings.student_id, settings.reference_time))
    assert first.focus == FOCUS
    history = [{"role": "user", "content": "作業二"}, {"role": "assistant", "content": first.answer}]
    second = backend.answer(AnswerRequest("我想查成績", settings.student_id, settings.reference_time, history, first.focus))
    assert second.focus == FOCUS
    assert len(requests) == 3
    for messages in requests[1:]:
        assert "C01-HW2" in messages[0]["content"] and "C02-HW2" in messages[0]["content"]
        assert messages[1:3] == history
    third = backend.answer(AnswerRequest("換個話題，解釋排序演算法", settings.student_id,
                                        settings.reference_time, history, second.focus))
    assert third.focus == {"candidates": [], "confirmed": False}


@pytest.mark.parametrize("candidate", [
    {"type": "assignment", "course_id": "C01", "entity_id": "C02-HW2"},
    {"type": "assignment", "course_id": "C99", "entity_id": "secret"},
    {"type": "task", "course_id": None, "entity_id": "nonexistent"},
])
def test_model_cannot_invent_or_cross_scope_focus(candidate):
    class Model:
        def complete(self, messages, *, response_schema=None):
            return Completion(json.dumps({"calls": [], "reply": "不該接受", "focus_action": "replace",
                "focus": {"candidates": [candidate], "confirmed": True}}), "fixture", {})
    settings = Settings()
    with pytest.raises(ModelError, match="焦點"):
        create_backend(settings, client=Model()).answer(AnswerRequest("查作業", settings.student_id, settings.reference_time))


def test_failed_save_can_be_retried_without_another_model_request(monkeypatch):
    import tronclass.factory
    from tronclass.conversations import ConversationRepository, ConversationError
    calls = []
    original = ConversationRepository.append

    class Backend:
        def answer(self, request, progress=None):
            calls.append(request)
            return AnswerResult("仍可保存的回答", "fixture", .01, "d", "p")

    def fail(*args):
        raise ConversationError("測試儲存空間暫時無法使用")

    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    monkeypatch.setattr(tronclass.factory, "create_backend", lambda *a, **kw: Backend())
    monkeypatch.setattr(ConversationRepository, "append", fail)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    app.chat_input[0].set_value("不要遺失這題").run()
    assert not app.exception and app.chat_input[0].disabled
    assert app.session_state["messages"] == []
    assert any("測試儲存空間" in error.value for error in app.error)
    monkeypatch.setattr(ConversationRepository, "append", original)
    button(app, "重試保存回答").click().run()
    assert not app.exception and len(calls) == 1
    assert [m["content"] for m in app.session_state["messages"]] == ["不要遺失這題", "仍可保存的回答"]


def test_deleting_a_room_during_answer_does_not_hide_the_unsaved_answer(monkeypatch):
    import tronclass.factory
    from tronclass.conversations import ConversationRepository, source_identity
    from pathlib import Path
    deleted = []

    class Backend:
        def answer(self, request, progress=None):
            repo = ConversationRepository(Path(os.environ["TRONCLASS_CONVERSATIONS_DB_PATH"]),
                                          source_identity(Settings().db_path), request.student_id)
            old = repo.list_rooms()[0]
            deleted.append(old["id"])
            repo.delete(old["id"], old["revision"])
            return AnswerResult("尚未保存但可以下載的回答", "fixture", .01, "d", "p")

    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    monkeypatch.setattr(tronclass.factory, "create_backend", lambda *a, **kw: Backend())
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=20).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    app.chat_input[0].set_value("問題").run()
    assert not app.exception
    assert app.session_state["chat_room"] != deleted[0]
    assert any("尚未保存但可以下載的回答" in item.value for item in app.markdown)
    assert app.session_state["messages"] == []


def test_focus_can_narrow_to_one_candidate_and_retain_cannot_change_saved_scope():
    from tronclass.dialogue import resolve_focus
    catalog = [*FOCUS["candidates"], {"type": "assignment", "course_id": "C01", "entity_id": "C01-HW3"}]
    narrowed = {"candidates": [FOCUS["candidates"][1]], "confirmed": True}
    assert resolve_focus({"focus_action": "replace", "focus": narrowed}, FOCUS, catalog) == narrowed
    assert resolve_focus({"focus_action": "retain", "focus": narrowed}, FOCUS, catalog) == FOCUS
    with pytest.raises(ModelError, match="焦點"):
        resolve_focus({"focus_action": "retain", "focus": FOCUS}, FOCUS, [])


@pytest.mark.parametrize("bad", [
    {"candidates": [], "confirmed": True},
    {"candidates": FOCUS["candidates"], "confirmed": True},
    {"candidates": [{"type": [], "course_id": "C01", "entity_id": "x"}], "confirmed": False},
    {"candidates": [], "confirmed": "false"},
])
def test_malformed_focus_is_a_safe_model_error(bad):
    from tronclass.dialogue import validate_focus
    with pytest.raises(ModelError, match="焦點"):
        validate_focus(bad)
