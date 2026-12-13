import json

import pytest

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.dialogue import EMPTY_FOCUS, resolve_focus
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError


CATALOG = [
    {'type': 'course', 'course_id': 'C01', 'entity_id': 'C01'},
    {'type': 'task', 'course_id': None, 'entity_id': 'P01'},
    {'type': 'task', 'course_id': None, 'entity_id': 'P03'},
    {'type': 'assignment', 'course_id': 'C02', 'entity_id': 'C02-HW2'},
]
MULTIPLE = {'candidates': [CATALOG[1], CATALOG[2]], 'confirmed': False}


@pytest.mark.parametrize('redundant_focus', [
    {'candidates': [], 'confirmed': True},
    {'candidates': MULTIPLE['candidates'], 'confirmed': True},
    {'candidates': [{'type': 'task', 'course_id': 'C01', 'entity_id': 'P03'}], 'confirmed': True},
])
def test_retain_uses_saved_focus_without_reconstructing_it(redundant_focus):
    assert resolve_focus({'focus_action': 'retain', 'focus': redundant_focus}, EMPTY_FOCUS, CATALOG) == EMPTY_FOCUS
    assert resolve_focus({'focus_action': 'retain', 'focus': redundant_focus}, MULTIPLE, CATALOG) == MULTIPLE


def test_clear_uses_empty_focus_even_with_redundant_model_candidates():
    assert resolve_focus({'focus_action': 'clear', 'focus': MULTIPLE}, MULTIPLE, CATALOG) == EMPTY_FOCUS


def test_replace_valid_task_candidates_normalizes_annotation_not_identity():
    proposed = {'candidates': [dict(CATALOG[1], course_id='C01'), CATALOG[2]], 'confirmed': True}
    assert resolve_focus({'focus_action': 'replace', 'focus': proposed}, EMPTY_FOCUS, CATALOG) == MULTIPLE
    for candidate in [
        {'type': 'task', 'course_id': None, 'entity_id': 'OTHER-STUDENT-TASK'},
        {'type': 'assignment', 'course_id': 'C01', 'entity_id': 'C02-HW2'},
    ]:
        with pytest.raises(ModelError):
            resolve_focus({'focus_action': 'replace', 'focus': {'candidates': [candidate], 'confirmed': True}}, EMPTY_FOCUS, CATALOG)


@pytest.mark.parametrize('question', ['你剛剛排了什麼？', '剛才的安排有哪些？', '前面那份計畫再說一次'])
def test_schedule_recall_after_tool_overview_keeps_history_and_needs_no_retry(question):
    history = [
        {'role': 'user', 'content': '幫我做個今日計畫'},
        {'role': 'assistant', 'content': '18:00–18:45整理小組報告資料P01；18:45–20:00完成資料結構練習P03，共120分鐘。'},
        {'role': 'user', 'content': '你能用甚麼工具'},
        {'role': 'assistant', 'content': '可以查課程、個人待辦與task_plan。'},
    ]
    requests = []

    class Model:
        def complete(self, messages, *, response_schema=None):
            requests.append(messages)
            assert messages[1:] == history + [{'role': 'user', 'content': question}]
            assert response_schema is not None
            return Completion(json.dumps({
                'calls': [], 'reply': history[1]['content'], 'focus_action': 'retain',
                'focus': {'candidates': [CATALOG[1], CATALOG[2]], 'confirmed': True},
            }), 'fixture', {})

    settings = Settings()
    result = create_backend(settings, client=Model()).answer(AnswerRequest(
        question, settings.student_id, settings.reference_time, history, EMPTY_FOCUS))
    assert 'P01' in result.answer and 'P03' in result.answer
    assert result.focus == EMPTY_FOCUS
    assert result.tool_calls == []
    # One planner request plus the reviewer agent's check of the direct reply.
    assert len(requests) == 1 and result.metadata['model_calls'] == 2


def test_recall_uses_the_same_saved_room_after_page_reopen(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from tronclass.config import ROOT
    from dataclasses import asdict
    from tronclass.contracts import AnswerResult
    from tronclass.conversations import ConversationRepository, conversation_path, source_identity
    import tronclass.llm

    settings = Settings()
    repo = ConversationRepository(conversation_path(), source_identity(settings.db_path), settings.student_id)
    room = repo.create('今日安排')
    answer = 'P01整理小組資料45分鐘，P03資料結構練習75分鐘，共120分鐘。'
    record = {'result': asdict(AnswerResult(answer, 'fixture', .01, 'd', 'p'))}
    repo.append(room['id'], 0, '幫我做個今日計畫', answer, record, EMPTY_FOCUS)
    repo.append(room['id'], 1, '你能用甚麼工具', '可以查課程、待辦與排程。', record, EMPTY_FOCUS)
    requests = []

    class Model:
        def complete(self, messages, *, response_schema=None):
            requests.append(messages)
            assert messages[2]['content'] == answer
            return Completion(json.dumps({'calls': [], 'reply': answer, 'focus_action': 'retain',
                'focus': {'candidates': [], 'confirmed': True}}), 'fixture', {})

    monkeypatch.setenv('OLLAMA_MODEL', 'fixture')
    monkeypatch.setattr(tronclass.llm, 'create_model_client', lambda *a, **kw: Model())
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=25).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    app.chat_input[0].set_value('你剛剛排了什麼？').run()
    assert not app.exception and not app.error
    saved = repo.load(room['id'])
    assert len(saved['messages']) == 6
    assert saved['messages'][-1]['content'] == answer
    assert saved['focus'] == EMPTY_FOCUS
    reopened = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=25).run()
    assert reopened.session_state['chat_room'] == room['id']
    assert reopened.session_state['messages'][-1]['content'] == answer
    assert len(requests) == 1
