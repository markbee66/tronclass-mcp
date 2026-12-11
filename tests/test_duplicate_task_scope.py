import json

import pytest

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError
from tronclass.planning import PlannerRepository, planner_path


def focus(task):
    return {'candidates':[{'type':'task','course_id':task.get('course_id'),'entity_id':task['task_id']}],'confirmed':True}


def model(actions, selected_focus=None):
    class Model:
        def complete(self,messages,*,response_schema=None):
            return Completion(json.dumps({'calls':[],'reply':'','actions':actions,
                'focus_action':'replace' if selected_focus else 'clear',
                'focus':selected_focus or {'candidates':[],'confirmed':False}}),'fixture',{})
    return Model()


def progress(task_id):
    return {'tool':'update_task_progress','arguments':dict(task_id=task_id,completed_minutes=30,remaining_minutes=90,progress_note='三題')}


def test_new_task_receipt_sets_focus_to_real_new_id_and_blocks_old_duplicate():
    s=Settings(); repo=PlannerRepository(planner_path(),s.student_id)
    old=repo.add_task('測試統計練習',120,2,None,'personal',[])
    creation={'tool':'add_personal_task','arguments':dict(title='測試統計練習',estimated_minutes=120,importance=2,
        deadline=None,source='personal',dependencies=[],course_id=None,goal_ids=[])}
    created=create_backend(s,client=model([creation])).answer(AnswerRequest('請新增「測試統計練習」，預估120分鐘',s.student_id,s.reference_time))
    new=created.metadata['updates'][0]
    assert created.focus==focus(new) and new['task_id']!=old['task_id']
    before=repo.state()
    # The model even proposes switching focus to the old task. That alone is
    # insufficient authority to redirect an ambiguous follow-up: ask, keep the focus.
    asked=create_backend(s,client=model([progress(old['task_id'])],focus(old))).answer(AnswerRequest(
        '請把「測試統計練習」更新為已投入30分鐘、剩餘90分鐘',s.student_id,s.reference_time,focus=created.focus))
    assert asked.metadata['route']=='clarification' and '同名' in asked.answer and not asked.metadata['updates']
    assert asked.focus==created.focus
    assert repo.state()==before
    result=create_backend(s,client=model([progress(new['task_id'])],focus(new))).answer(AnswerRequest(
        '請把「測試統計練習」更新為已投入30分鐘、剩餘90分鐘',s.student_id,s.reference_time,focus=created.focus))
    assert result.metadata['updates'][0]['task_id']==new['task_id']
    tasks={t['task_id']:t for t in repo.state()['tasks']}
    assert tasks[old['task_id']]['remaining_minutes']==120
    assert tasks[new['task_id']]['remaining_minutes']==90


def test_ambiguous_update_with_no_confirmed_focus_blocks_entire_batch():
    s=Settings(); repo=PlannerRepository(planner_path(),s.student_id)
    first=repo.add_task('同名',120,2,None,'personal',[])
    repo.add_task('同名',120,2,None,'personal',[])
    before=repo.state()
    actions=[{'tool':'add_availability','arguments':dict(start_at='2026-11-01T18:00:00+08:00',end_at='2026-11-01T19:00:00+08:00')},progress(first['task_id'])]
    asked=create_backend(s,client=model(actions,focus(first))).answer(AnswerRequest('請更新「同名」的進度並新增時段',s.student_id,s.reference_time))
    assert asked.metadata['route']=='clarification' and '同名' in asked.answer
    # Without an earlier focus, both same-name tasks are kept as unconfirmed candidates.
    assert not asked.focus['confirmed'] and len(asked.focus['candidates'])==2
    assert repo.state()==before


def test_explicit_full_id_can_select_old_task_without_overriding_model_action():
    s=Settings(); repo=PlannerRepository(planner_path(),s.student_id)
    old=repo.add_task('同名',120,2,None,'personal',[])
    new=repo.add_task('同名',120,2,None,'personal',[])
    result=create_backend(s,client=model([progress(old['task_id'])],focus(old))).answer(AnswerRequest(
        f"請更新任務{old['task_id']}，已投入30分鐘、剩餘90分鐘",s.student_id,s.reference_time,focus=focus(new)))
    assert result.metadata['updates'][0]['task_id']==old['task_id']


def test_explicit_new_id_overrides_stale_focus_as_a_constraint_not_as_a_rewrite():
    s=Settings(); repo=PlannerRepository(planner_path(),s.student_id)
    old=repo.add_task('同名',120,2,None,'personal',[])
    new=repo.add_task('同名',120,2,None,'personal',[])
    before=repo.state()
    asked=create_backend(s,client=model([progress(old['task_id'])],focus(old))).answer(AnswerRequest(
        f"請更新任務{new['task_id']}，已投入30分鐘、剩餘90分鐘",s.student_id,s.reference_time,focus=focus(old)))
    assert asked.metadata['route']=='clarification' and '同名' in asked.answer
    assert repo.state()==before


def test_saved_room_keeps_new_task_identity_after_restart_and_rejects_old_id(monkeypatch):
    from streamlit.testing.v1 import AppTest
    from tronclass.config import ROOT
    import tronclass.llm
    s=Settings(); repo=PlannerRepository(planner_path(),s.student_id)
    old=repo.add_task('同名測試',120,2,None,'personal',[])
    class Model:
        def complete(self,messages,*,response_schema=None):
            assert response_schema is not None
            if '新增' in messages[-1]['content']:
                actions=[{'tool':'add_personal_task','arguments':dict(title='同名測試',estimated_minutes=120,
                    importance=2,deadline=None,source='personal',dependencies=[],course_id=None,goal_ids=[])}]
            else:
                actions=[progress(old['task_id'])]
            return Completion(json.dumps({'calls':[],'reply':'','actions':actions,
                'focus_action':'clear','focus':{'candidates':[],'confirmed':False}}),'fixture',{})
    monkeypatch.setenv('OLLAMA_MODEL','fixture')
    monkeypatch.setattr(tronclass.llm,'create_model_client',lambda *a,**kw:Model())
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=25).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    app.chat_input[0].set_value('請新增個人待辦「同名測試」，預估120分鐘').run()
    assert not app.exception and not app.error
    new=app.session_state['records'][-1]['result']['metadata']['updates'][0]
    assert app.session_state['dialogue_focus']==focus(new)
    reopened=AppTest.from_file(str(ROOT/'app.py'),default_timeout=25).run()
    reopened.selectbox(key='ollama_mode').select('本機 Ollama').run()
    assert reopened.session_state['dialogue_focus']==focus(new)
    before=repo.state()
    reopened.chat_input[0].set_value('請把「同名測試」更新為已投入30分鐘、剩餘90分鐘').run()
    assert not reopened.error and '同名' in reopened.session_state['messages'][-1]['content']
    assert repo.state()==before
    assert reopened.session_state['dialogue_focus']==focus(new)
