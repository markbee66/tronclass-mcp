import json

import pytest

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion
from tronclass.planning import PlannerRepository, planner_path


QUESTION = '請把「測試統計練習」更新為已投入30分鐘、預估剩餘90分鐘，剩餘工作說明是「還有最後三題」。'


def test_progress_tool_result_is_confirmed_without_a_second_model_response():
    repo = PlannerRepository(planner_path(), Settings().student_id)
    task = repo.add_task('測試統計練習', 120, 2, None, 'personal', [])
    requests = []

    class Model:
        def complete(self, messages, *, response_schema=None):
            requests.append(messages)
            assert response_schema is not None
            actions = [{'tool': 'update_task_progress', 'arguments': {
                'task_id': task['task_id'], 'completed_minutes': 30,
                'remaining_minutes': 90, 'progress_note': '還有最後三題'}}]
            return Completion(json.dumps({'calls': [], 'reply': '我沒有更新個人待辦工具', 'actions': actions}), 'fixture', {})

    s = Settings()
    result = create_backend(s, client=Model()).answer(AnswerRequest(QUESTION, s.student_id, s.reference_time))
    saved = next(t for t in repo.state()['tasks'] if t['task_id'] == task['task_id'])
    assert (saved['completed_minutes'],saved['remaining_minutes'],saved['progress_note']) == (30,90,'還有最後三題')
    assert saved['estimated_minutes'] == 120 and saved['status'] == 'in_progress'
    assert '30' in result.answer and '90' in result.answer and '還有最後三題' in result.answer
    assert '沒有更新' not in result.answer
    assert len(requests) == 1 and result.metadata['model_calls'] == 2  # + the reviewer agent's check of the plan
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
    assert result.metadata['model_calls'] == 2  # planner and its reviewer; no answering request


def test_host_does_not_infer_missing_model_actions_from_question_text():
    repo=PlannerRepository(planner_path(),Settings().student_id)
    repo.add_task('測試統計練習',120,2,None,'personal',[])
    before=repo.state()
    class Model:
        def complete(self,messages,*,response_schema=None):
            return Completion(json.dumps({'calls':[],'reply':'請確認需修改的項目。','actions':[]}), 'fixture', {})
    s=Settings()
    result=create_backend(s,client=Model()).answer(AnswerRequest(QUESTION,s.student_id,s.reference_time))
    assert not result.metadata['updates'] and repo.state()==before


def test_only_completed_time_is_not_subtracted_from_the_original_estimate():
    repo=PlannerRepository(planner_path(),Settings().student_id)
    task=repo.add_task('測試統計練習',120,2,None,'personal',[])
    class Model:
        def complete(self,messages,*,response_schema=None):
            return Completion(json.dumps({'calls':[],'reply':'','actions':[{'tool':'update_task_progress','arguments':{
                'task_id':task['task_id'],'completed_minutes':30,'remaining_minutes':None,'progress_note':None}}]}), 'fixture', {})
    s=Settings()
    create_backend(s,client=Model()).answer(AnswerRequest('請把「測試統計練習」更新為已投入30分鐘',s.student_id,s.reference_time))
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
                state=json.loads(messages[0]['content'].split('<learning_state>\n')[1].split('\n</learning_state>')[0])
                task=next(t for t in state['tasks'] if t['title']=='測試統計練習')
                actions=[{'tool':'update_task_progress','arguments':dict(task_id=task['task_id'],completed_minutes=30,remaining_minutes=90,progress_note='還有最後三題')}]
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
