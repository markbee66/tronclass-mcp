"""Write safety: right task, the user's own numbers, saved result checked, and clarify instead of guessing."""
import json

import pytest

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.learning_actions import (ClarificationNeeded, requested_quantities, saved_update_receipt,
                                        validate_task_targets, verify_saved, verify_values)
from tronclass.llm import Completion
from tronclass.planning import PlannerRepository, planner_path

NO_FOCUS = {'candidates': [], 'confirmed': False}


def state():
    return PlannerRepository(planner_path(), Settings().student_id).state()


def progress(task_id, completed=None, remaining=None, note=None):
    return {'tool': 'update_task_progress', 'arguments': dict(task_id=task_id, completed_minutes=completed,
                                                             remaining_minutes=remaining, progress_note=note)}


def confirmed(task_id):
    return {'candidates': [{'type': 'task', 'course_id': None, 'entity_id': task_id}], 'confirmed': True}


def test_named_task_must_be_the_target():
    question = '請把資料結構練習改成剩餘30分鐘'
    validate_task_targets([progress('P03', remaining=30)], state(), NO_FOCUS, question)
    with pytest.raises(ClarificationNeeded) as caught:
        validate_task_targets([progress('P06', remaining=30)], state(), NO_FOCUS, question)
    assert '完成資料結構練習' in str(caught.value) and '複習統計學筆記' in str(caught.value)
    assert [task['task_id'] for task in caught.value.candidates] == ['P03']


def test_focus_cannot_override_a_differently_named_task():
    with pytest.raises(ClarificationNeeded):
        validate_task_targets([{'tool': 'set_task_status', 'arguments': {'task_id': 'P03', 'status': 'done'}}],
                              state(), confirmed('P03'), '請把複習統計學筆記標記完成')


def test_this_task_needs_a_confirmed_focus():
    action = {'tool': 'set_task_status', 'arguments': {'task_id': 'P03', 'status': 'done'}}
    with pytest.raises(ClarificationNeeded, match='選擇目前任務'):
        validate_task_targets([action], state(), NO_FOCUS, '請把這件任務標記完成')
    validate_task_targets([action], state(), confirmed('P03'), '請把這件任務標記完成')


def test_explicit_identifier_is_a_constraint():
    with pytest.raises(ClarificationNeeded):
        validate_task_targets([progress('P06', remaining=30)], state(), confirmed('P06'), '請把P03改成剩30分鐘')


@pytest.mark.parametrize('question, field, value', [
    ('請把P03改成剩一個半小時', 'remaining_minutes', 90),
    ('請把P03改成剩兩小時', 'remaining_minutes', 120),
    ('請把P03改成剩1.5小時', 'remaining_minutes', 90),
    ('請把P03改成剩半小時', 'remaining_minutes', 30),
    ('我P03做了1小時30分', 'completed_minutes', 90),
    ('P03剩下九十分鐘', 'remaining_minutes', 90),
    ('P03剩下一百二十分鐘', 'remaining_minutes', 120),
    ('請把P03更新為已投入３０分鐘', 'completed_minutes', 30),
])
def test_spoken_quantities_are_read_as_minutes(question, field, value):
    _, by_field = requested_quantities(question)
    assert value in by_field[field]
    verify_values([progress('P03', **{field.split('_')[0]: value})], question, state())


def test_values_must_come_from_the_message_and_stay_in_their_field():
    question = '請把P03更新為已做30分鐘、剩餘45分鐘'
    verify_values([progress('P03', completed=30, remaining=45)], question, state())
    with pytest.raises(ClarificationNeeded) as caught:
        verify_values([progress('P03', completed=30, remaining=54)], question, state())
    assert '54' in str(caught.value) and '45' in str(caught.value)
    with pytest.raises(ClarificationNeeded):  # swapped fields
        verify_values([progress('P03', completed=45, remaining=30)], question, state())


def test_missing_numbers_are_asked_for_not_invented():
    with pytest.raises(ClarificationNeeded, match='沒有提供'):
        verify_values([progress('P03', remaining=60)], '請更新P03的進度', state())
    with pytest.raises(ClarificationNeeded):
        verify_values([{'tool': 'add_personal_task', 'arguments': dict(
            title='閱讀', estimated_minutes=30, importance=2, deadline=None, source='personal', dependencies=[],
            course_id=None, goal_ids=[])}], '請新增閱讀任務', state())


def test_finished_work_may_set_zero_and_unchanged_values_are_not_questioned():
    verify_values([progress('P03', remaining=0)], '我已經做完P03了', state())
    # The model may repeat the saved estimate (75) while changing only the deadline.
    verify_values([{'tool': 'update_personal_task', 'arguments': {'task_id': 'P03', 'changes': {
        'estimated_minutes': 75, 'remaining_minutes': 40}}}], '請把P03剩餘改成40分鐘', state())


def test_saved_values_are_compared_with_the_request():
    before = state()['tasks']
    action = progress('P03', completed=30, remaining=45)
    saved = dict(next(t for t in before if t['task_id'] == 'P03'), completed_minutes=30, remaining_minutes=45,
                 status='in_progress')
    checks = verify_saved([action], [saved], before)
    assert checks == [{'differences': [], 'notes': ['狀態依規則改為「進行中」（已更新剩餘工時）。'], 'unhandled': []}]
    receipt = saved_update_receipt([saved], tasks=before, checks=checks)
    assert '保存值與要求一致' in receipt and '狀態依規則改為「進行中」' in receipt
    wrong = verify_saved([action], [dict(saved, remaining_minutes=50)], before)
    assert wrong[0]['differences'] == [['remaining_minutes', 45, 50]]
    assert '要求 預估剩餘分鐘=45，實際保存 50' in saved_update_receipt([dict(saved, remaining_minutes=50)],
                                                                tasks=before, checks=wrong)


def model(actions):
    class Model:
        calls = 0

        def complete(self, messages, *, response_schema=None):
            self.calls += 1
            return Completion(json.dumps({'calls': [{'tool': 'personal_tasks', 'course_id': None}], 'reply': '',
                                          'actions': actions, 'focus_action': 'clear',
                                          'focus': NO_FOCUS}), 'fixture', {})
    return Model()


def test_wrong_target_becomes_a_saved_clarification_without_writes_or_queries():
    s = Settings()
    before = state()
    fake = model([progress('P06', remaining=30)])
    result = create_backend(s, client=fake).answer(
        AnswerRequest('請把資料結構練習改成剩餘30分鐘', s.student_id, s.reference_time))
    assert result.metadata['route'] == 'clarification' and result.metadata['answer_source'] == 'clarification'
    # A wrong pick among named tasks goes back to the planner once; the same pick again becomes a question.
    assert not result.metadata['updates'] and not result.tool_calls and fake.calls == 2
    assert [(r['attempt'], r['decision']) for r in result.metadata['handoffs'] if r['role'] == 'planner'] == [
        (1, 'revise'), (2, 'clarification')]
    assert '本輪未保存任何變更' in result.answer and '完成資料結構練習' in result.answer
    assert state() == before


def test_valid_update_receipt_is_checked_against_the_request():
    s = Settings()
    result = create_backend(s, client=model([progress('P03', completed=30, remaining=45)])).answer(
        AnswerRequest('請把P03更新為已做30分鐘、剩餘45分鐘', s.student_id, s.reference_time))
    assert '保存值與要求一致' in result.answer
    assert result.metadata['save_checks'][0]['differences'] == []


def test_clarification_is_kept_in_the_room_instead_of_an_error(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from tronclass.config import ROOT
    import tronclass.llm
    fake = model([progress('P03', completed=30, remaining=54)])
    monkeypatch.setenv('OLLAMA_MODEL', 'fixture')
    monkeypatch.setattr(tronclass.llm, 'create_model_client', lambda *a, **kw: fake)
    before = state()
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=25).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    app.chat_input[0].set_value('請把P03更新為已做30分鐘、剩餘45分鐘').run()
    assert not app.exception and not app.error
    assert '本輪未保存任何變更' in app.session_state['messages'][-1]['content']
    assert state() == before
