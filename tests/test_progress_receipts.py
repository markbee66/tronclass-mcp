import json

import pytest

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion
from tronclass.planning import PlannerRepository, planner_path


QUESTION = '請把「測試統計練習」更新為已投入30分鐘、預估剩餘90分鐘，剩餘工作說明是「還有最後三題」。'


def test_progress_descriptions_do_not_replace_task_id_or_title_descriptions():
    from tronclass.learning_actions import action_schema, TEXT, MINUTES
    before_text, before_minutes = dict(TEXT), dict(MINUTES)
    schema = action_schema(['C01'])
    update = next(v for v in schema['items']['anyOf'] if v['properties']['tool']['enum'] == ['update_task'])
    fields = update['properties']['arguments']['properties']
    assert fields['task_id'].get('description') != '學生提供的剩餘工作說明'
    assert TEXT == before_text and MINUTES == before_minutes


@pytest.mark.parametrize('omitted', [True, False])
def test_explicit_progress_is_saved_in_full_and_confirmed_from_the_receipt(omitted):
    repo = PlannerRepository(planner_path(), Settings().student_id)
    task = repo.add_task('測試統計練習', 120, 2, None, 'personal', [])
    requests = []

    class Model:
        def complete(self, messages, *, response_schema=None):
            requests.append(messages)
            assert response_schema is not None, '單純更新不應再讓回答模型否認保存結果'
            actions = [] if omitted else [{'tool': 'update_task', 'arguments': {
                'task_id': task['task_id'], 'changes': {'completed_minutes': 30, 'progress_note': '還有最後三題'}}}]
            return Completion(json.dumps({'calls': [], 'reply': '我沒有更新個人待辦工具', 'actions': actions}), 'fixture', {})

    s = Settings()
    result = create_backend(s, client=Model()).answer(AnswerRequest(QUESTION, s.student_id, s.reference_time))
    saved = next(t for t in repo.state()['tasks'] if t['task_id'] == task['task_id'])
    assert saved['completed_minutes'] == 30
    assert saved['remaining_minutes'] == 90
    assert saved['progress_note'] == '還有最後三題'
    assert saved['estimated_minutes'] == 120
    assert saved['status'] == 'in_progress'
    assert '30' in result.answer and '90' in result.answer and '還有最後三題' in result.answer
    assert '沒有更新' not in result.answer
    assert len(requests) == result.metadata['model_calls'] == 1
    assert result.metadata['route'] == 'updates'


def test_ambiguous_named_task_is_not_updated_from_explicit_values():
    repo = PlannerRepository(planner_path(), Settings().student_id)
    for _ in range(2):
        repo.add_task('測試統計練習', 120, 2, None, 'personal', [])

    class Model:
        def complete(self, messages, *, response_schema=None):
            return Completion(json.dumps({'calls': [], 'reply': '有兩件同名任務，請確認要改哪一件。', 'actions': []}), 'fixture', {})

    s = Settings()
    result = create_backend(s, client=Model()).answer(AnswerRequest(QUESTION, s.student_id, s.reference_time))
    assert not result.metadata['updates']
    assert all(t['remaining_minutes'] == 120 for t in repo.state()['tasks'] if t['title'] == '測試統計練習')


def test_successful_creation_has_an_authoritative_receipt_and_no_second_inference():
    class Model:
        def complete(self, messages, *, response_schema=None):
            assert response_schema is not None
            return Completion(json.dumps({'calls': [], 'reply': '無法新增', 'actions': [
                {'tool': 'add_personal_task', 'arguments': dict(title='測試閱讀', estimated_minutes=20,
                 importance=2, deadline=None, source='personal', dependencies=[], course_id=None, goal_ids=[])}]}), 'fixture', {})
    s = Settings()
    result = create_backend(s, client=Model()).answer(AnswerRequest('請新增測試閱讀，預估20分鐘', s.student_id, s.reference_time))
    assert '已保存' in result.answer and '測試閱讀' in result.answer and '20' in result.answer
    assert result.metadata['model_calls'] == 1


@pytest.mark.parametrize('question', [
    '如果把「測試統計練習」更新為剩餘90分鐘會怎樣？',
    '不要把「測試統計練習」更新為剩餘90分鐘',
    '請把「不存在的名稱」更新為剩餘90分鐘',
    '請把「測試統計練習」更新為剩餘90分鐘或剩餘60分鐘',
    '請新增「另一件」，再把「測試統計練習」更新為剩餘90分鐘',
])
def test_explicit_progress_does_not_guess_or_apply_hypotheticals(question):
    from tronclass.learning_actions import explicit_progress_update
    repo = PlannerRepository(planner_path(), Settings().student_id)
    repo.add_task('測試統計練習',120,2,None,'personal',[])
    assert explicit_progress_update(question,repo.state()) is None


def test_only_completed_time_is_not_subtracted_from_the_original_estimate():
    from tronclass.learning_actions import explicit_progress_update
    repo = PlannerRepository(planner_path(), Settings().student_id)
    task = repo.add_task('測試統計練習',120,2,None,'personal',[])
    action = explicit_progress_update('請把「測試統計練習」更新為已投入30分鐘',repo.state())
    assert action['arguments']['changes'] == {'completed_minutes':30}
    repo.apply_updates([action])
    assert next(t for t in repo.state()['tasks'] if t['task_id']==task['task_id'])['remaining_minutes']==120


def test_add_then_progress_update_through_chat_is_saved_and_survives_reopen(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from tronclass.config import ROOT
    import tronclass.llm

    class Model:
        def complete(self,messages,*,response_schema=None):
            assert response_schema is not None
            if '新增一個個人待辦' in messages[-1]['content']:
                actions=[{'tool':'add_personal_task','arguments':dict(title='測試統計練習',estimated_minutes=120,
                    importance=2,deadline=None,source='personal',dependencies=[],course_id=None,goal_ids=[])}]
            else:
                # Reproduce a model that omits the update and denies its capability.
                actions=[]
            return Completion(json.dumps({'calls':[],'reply':'沒有更新工具','actions':actions}), 'fixture', {})

    monkeypatch.setenv('OLLAMA_MODEL','fixture')
    monkeypatch.setattr(tronclass.llm,'create_model_client',lambda *a,**kw:Model())
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=25).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    app.chat_input[0].set_value('請新增一個個人待辦，名稱是「測試統計練習」，預估120分鐘，重要性中，沒有截止時間，也沒有前置任務。').run()
    app.chat_input[0].set_value(QUESTION).run()
    assert not app.exception and not app.error
    assert '90' in app.session_state['messages'][-1]['content']
    assert '沒有更新' not in app.session_state['messages'][-1]['content']
    reopened=AppTest.from_file(str(ROOT/'app.py'),default_timeout=25).run()
    assert '90' in reopened.session_state['messages'][-1]['content']
    repo=PlannerRepository(planner_path(),Settings().student_id)
    saved=next(t for t in repo.state()['tasks'] if t['title']=='測試統計練習')
    assert (saved['completed_minutes'],saved['remaining_minutes'],saved['progress_note'])==(30,90,'還有最後三題')
