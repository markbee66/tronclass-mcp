"""Recalling an earlier schedule shows that answer's saved plan; nothing is re-planned or written."""
import json
from dataclasses import asdict

import pytest

from tronclass.config import ROOT, Settings
from tronclass.contracts import AnswerRequest, AnswerResult
from tronclass.dialogue import EMPTY_FOCUS
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError
from tronclass.mcp_bridge import call_mcp
from tronclass.plan_recall import plan_index, saved_plans

FOCUS = {'candidates': [{'type': 'task', 'course_id': None, 'entity_id': 'P01'}], 'confirmed': True}


def plan(date='2026-10-31', budget=120):
    return call_mcp(Settings(), 'task_plan', {'course_id': None, 'date': date, 'time_budget_minutes': budget})[0]


def turn(tool_results=(), timestamp='2026-12-11T01:00:00+00:00'):
    result = asdict(AnswerResult('回答', 'fixture', .01, 'c', 'p', metadata={'tool_results': list(tool_results)}))
    return {'timestamp': timestamp, 'result': result}


def plan_turn(date='2026-10-31', budget=120):
    return turn([{'tool': 'task_plan', 'course_id': None, 'date': date, 'time_budget_minutes': budget,
                  **plan(date, budget)}])


class Model:
    def __init__(self, plan_fields, answer='依資料回答。'):
        self.plan, self.answer, self.requests = plan_fields, answer, []

    def complete(self, messages, *, response_schema=None):
        self.requests.append((messages, response_schema))
        if response_schema:
            return Completion(json.dumps({'calls': [], 'reply': '', 'focus_action': 'clear',
                                          'focus': {'candidates': [], 'confirmed': False}, **self.plan}),
                              'fixture', {})
        return Completion(self.answer, 'fixture', {})


def ask(model, question, plans=(), focus=EMPTY_FOCUS):
    s = Settings()
    return create_backend(s, client=model).answer(AnswerRequest(
        question, s.student_id, s.reference_time, history=[], focus=focus, saved_plans=list(plans)))


def test_saved_plans_come_from_task_plan_results_with_their_answer_numbers():
    records = [turn(), plan_turn(), turn([{'tool': 'assignments', 'course_id': 'C01', 'records': []}]),
               plan_turn('2026-11-01', 60), {'result': None}]
    plans = saved_plans(records)
    assert [(p['ref'], p['answer_number'], p['plan']['date']) for p in plans] == [
        (1, 2, '2026-10-31'), (2, 4, '2026-11-01')]
    index = plan_index(plans)
    assert index[0]['ref'] == 1 and index[0]['answer_number'] == 2 and index[0]['time_budget_minutes'] == 120
    assert index[0]['scheduled'] and 'plan' not in index[0]


def test_recall_shows_the_original_plan_without_planning_again():
    plans = saved_plans([turn(), plan_turn()])
    # Progress saved after the plan must not leak into the recalled plan.
    call_mcp(Settings(), 'update_task_progress',
             {'task_id': 'P01', 'completed_minutes': 30, 'remaining_minutes': 15, 'progress_note': None})
    before = call_mcp(Settings(), 'planning_state')[0]
    model = Model({'recall_plan_ref': 1, 'calls': [{'tool': 'task_plan', 'course_id': None, 'date': '2026-10-31',
                                                     'time_budget_minutes': 120}], 'focus_action': 'retain'})
    result = ask(model, '你剛剛排了什麼？', plans, FOCUS)
    assert '引用第 2 則回答的原排程' in result.answer and '未重新排程' in result.answer
    assert '當時保存的實際進度' in result.answer
    assert '| 整理小組報告資料 | 0 分鐘 | 45 分鐘 |' in result.answer
    assert result.tool_calls == [] and result.metadata['tool_results'] == []
    assert 'task_plan' not in result.metadata['mcp']['executed_tools']
    assert result.metadata['route'] == 'recall' and result.metadata['answer_source'] == 'recalled_plan'
    recall = result.metadata['recall']
    assert recall['plan_ref'] == 1 and recall['answer_number'] == 2
    assert recall['skipped_calls'] == [{'tool': 'task_plan', 'course_id': None, 'date': '2026-10-31',
                                        'time_budget_minutes': 120}]
    assert len(model.requests) == 1 and result.focus == FOCUS
    assert call_mcp(Settings(), 'planning_state')[0] == before


def test_planner_sees_a_compact_index_and_a_recall_field():
    model = Model({'reply': '好的。'})
    ask(model, '前面那份計畫再說一次', saved_plans([plan_turn()]))
    messages, schema = model.requests[0]
    system = messages[0]['content']
    index = json.loads(system.split('<saved_plans>\n')[1].split('\n</saved_plans>')[0])
    assert index[0]['ref'] == 1 and index[0]['answer_number'] == 1
    assert 'recorded_progress' not in system.split('<saved_plans>')[1]
    assert schema['properties']['recall_plan_ref']['type'] == ['integer', 'null']
    assert 'recall_plan_ref' in system


def test_recall_without_saved_plans_says_so():
    result = ask(Model({'recall_plan_ref': 0}), '你剛剛排了什麼？')
    assert result.answer.startswith('此聊天室沒有先前的排程紀錄')
    assert result.metadata['answer_source'] == 'recall_missing' and result.tool_calls == []


def test_recall_of_an_unknown_ref_lists_the_saved_plans():
    result = ask(Model({'recall_plan_ref': 5}), '第五份排程？', saved_plans([turn(), plan_turn()]))
    assert '找不到指定的排程紀錄' in result.answer and '第 2 則回答' in result.answer


def test_recall_rejects_writes_in_the_same_turn():
    before = call_mcp(Settings(), 'planning_state')[0]
    model = Model({'recall_plan_ref': 1, 'actions': [{'tool': 'update_task_progress', 'arguments': {
        'task_id': 'P01', 'completed_minutes': 30, 'remaining_minutes': None, 'progress_note': None}}]})
    with pytest.raises(ModelError, match='回顧'):
        ask(model, '再列一次剛剛的安排，另外請更新整理小組報告資料的進度，已做30分鐘', saved_plans([plan_turn()]), FOCUS)
    assert call_mcp(Settings(), 'planning_state')[0] == before


@pytest.mark.parametrize('value', [True, -1, '1', 1.5])
def test_recall_ref_must_be_a_non_negative_integer(value):
    with pytest.raises(ModelError):
        ask(Model({'recall_plan_ref': value}), '你剛剛排了什麼？')


def test_rooms_only_recall_their_own_plans_and_survive_reopen(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from tronclass.conversations import ConversationRepository, conversation_path, source_identity
    import tronclass.llm

    settings = Settings()
    repo = ConversationRepository(conversation_path(), source_identity(settings.db_path), settings.student_id)
    planned = repo.create('今日安排')
    repo.append(planned['id'], 0, '幫我排兩小時', '（排程）', plan_turn(), EMPTY_FOCUS)
    other = repo.create('其他問題')
    seen = []

    class Recall:
        def complete(self, messages, *, response_schema=None):
            index = json.loads(messages[0]['content'].split('<saved_plans>\n')[1].split('\n</saved_plans>')[0])
            seen.append(index)
            return Completion(json.dumps({'calls': [], 'reply': '', 'recall_plan_ref': 1 if index else 0,
                                          'focus_action': 'retain',
                                          'focus': {'candidates': [], 'confirmed': False}}), 'fixture', {})

    before = call_mcp(settings, 'planning_state')[0]
    monkeypatch.setenv('OLLAMA_MODEL', 'fixture')
    monkeypatch.setattr(tronclass.llm, 'create_model_client', lambda *a, **kw: Recall())
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=25).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    assert app.session_state['chat_room'] == other['id']
    app.chat_input[0].set_value('你剛剛排了什麼？').run()
    assert not app.exception and not app.error
    assert seen[-1] == [] and repo.load(other['id'])['messages'][-1]['content'].startswith('此聊天室沒有先前的排程紀錄')

    app.selectbox(key='chat_room').select(planned['id']).run()
    app.chat_input[0].set_value('你剛剛排了什麼？').run()
    assert not app.exception and not app.error
    assert [item['answer_number'] for item in seen[-1]] == [1]
    first = repo.load(planned['id'])
    assert '引用第 1 則回答的原排程' in first['messages'][-1]['content']
    stored = first['records'][-1]
    assert stored['request']['saved_plans'] == [{'ref': 1, 'answer_number': 1}]
    assert stored['result']['tool_calls'] == []

    reopened = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=25).run()
    assert reopened.session_state['chat_room'] == planned['id']
    reopened.selectbox(key='ollama_mode').select('本機 Ollama').run()
    reopened.chat_input[0].set_value('再說一次剛剛的安排').run()
    assert not reopened.exception and not reopened.error
    again = repo.load(planned['id'])['messages'][-1]['content']
    assert again == first['messages'][-1]['content']
    assert [item['answer_number'] for item in seen[-1]] == [1]
    assert call_mcp(settings, 'planning_state')[0] == before


# Usage feedback 6: recalling must not depend on the planner filling recall_plan_ref.
PLAN_AGAIN = {'calls': [{'tool': 'task_plan', 'course_id': None, 'date': '2026-10-31', 'time_budget_minutes': 120}]}


def two_plans():
    return saved_plans([turn(), plan_turn(), turn(), plan_turn('2026-11-01', 60)])


@pytest.mark.parametrize('question,expected', [
    ('你剛剛排了什麼？', True), ('之前那份排程是什麼', True), ('第一份排程再給我看', True),
    ('上次的安排有哪些？', True), ('11/1 那份排程是什麼？', True),
    ('這週截止之前排得完嗎？', False), ('幫我排今晚的計畫', False), ('幫我排一份新的計畫', False),
])
def test_recall_intent_reads_the_question_itself(question, expected):
    from tronclass.plan_recall import recall_intent
    assert recall_intent(question) is expected


def test_feedback_missing_ref_with_a_new_task_plan_still_recalls_the_saved_plan():
    model = Model(PLAN_AGAIN)  # the planner forgot recall_plan_ref and planned again
    result = ask(model, '你剛剛排了什麼？', saved_plans([turn(), plan_turn()]))
    assert '引用第 2 則回答的原排程' in result.answer and '未重新排程' in result.answer
    assert result.metadata['route'] == 'recall' and result.tool_calls == []
    assert 'task_plan' not in result.metadata['mcp']['executed_tools']
    recall = result.metadata['recall']
    assert (recall['plan_ref'], recall['source']) == (1, 'program')
    assert recall['skipped_calls'] == PLAN_AGAIN['calls'] and '沒有填 recall_plan_ref' in recall['reason']
    assert len(model.requests) == 1  # decided by the program: no reviewer request


def test_several_saved_plans_and_an_unspecific_question_are_asked_about():
    model = Model(PLAN_AGAIN)
    result = ask(model, '之前那份排程是什麼？', two_plans())
    assert result.metadata['route'] == 'clarification' and result.tool_calls == []
    assert '有 2 份排程' in result.answer and '第 2 則回答' in result.answer and '第 4 則回答' in result.answer
    assert 'task_plan' not in result.metadata['mcp']['executed_tools']
    assert result.metadata['recall']['plan_ref'] is None


@pytest.mark.parametrize('question,model_ref,answer_number', [
    ('第一份排程是什麼？', None, 2),
    ('第一份排程是什麼？', 2, 2),       # the question's explicit choice wins over the planner's
    ('剛剛排的計畫是什麼？', None, 4),   # the latest one
    ('11/1 那份排程是什麼？', None, 4),
])
def test_the_question_picks_which_saved_plan(question, model_ref, answer_number):
    fields = {'recall_plan_ref': model_ref} if model_ref else PLAN_AGAIN
    result = ask(Model(fields), question, two_plans())
    assert f'引用第 {answer_number} 則回答的原排程' in result.answer
    assert result.metadata['recall']['answer_number'] == answer_number


def test_recall_and_replan_together_label_the_new_plan_as_new():
    result = ask(Model(PLAN_AGAIN), '你剛剛排了什麼？請依目前進度重新排一次', saved_plans([turn(), plan_turn()]))
    assert '引用第 2 則回答的原排程' in result.answer
    assert '依目前資料重新計算的新排程（不是先前的安排）' in result.answer
    assert result.answer.index('引用第 2 則回答') < result.answer.index('重新計算的新排程')
    assert [call['tool'] for call in result.tool_calls] == ['task_plan'] and result.metadata['recall']['replan']


def test_no_saved_plan_never_shows_a_new_plan_as_the_earlier_one():
    result = ask(Model(PLAN_AGAIN), '你剛剛排了什麼？')
    assert result.answer.startswith('此聊天室沒有先前的排程紀錄') and result.tool_calls == []
    assert 'task_plan' not in result.metadata['mcp']['executed_tools']
