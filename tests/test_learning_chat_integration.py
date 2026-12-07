import json

import pytest
from streamlit.testing.v1 import AppTest

from tronclass.config import ROOT, Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError
from tronclass.mcp_bridge import call_mcp


def button(app,label):
    return next(b for b in app.button if b.label==label)


def test_chat_progress_update_keeps_history_focus_and_survives_page_reopen(monkeypatch):
    import tronclass.llm
    focus={'candidates':[{'type':'task','course_id':None,'entity_id':'P03'}],'confirmed':True}
    class Model:
        def complete(self,messages,*,response_schema=None):
            if response_schema:
                change='actions' in response_schema['properties']
                plan={'calls':[{'tool':'personal_tasks','course_id':None}], 'reply':'',
                      'focus_action':'replace' if change else 'retain','focus':focus}
                if change:
                    plan['actions']=[{'tool':'update_personal_task','arguments':{'task_id':'P03','changes':{'completed_minutes':30,'remaining_minutes':45}}}]
                else:
                    assert any('已保存剩餘45分鐘' in m['content'] for m in messages[1:])
                return Completion(json.dumps(plan),'fixture',{})
            return Completion('P03已保存剩餘45分鐘。','fixture',{})
    monkeypatch.setenv('OLLAMA_MODEL','fixture')
    monkeypatch.setattr(tronclass.llm,'create_model_client',lambda *args,**kwargs:Model())
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=25).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    app.chat_input[0].set_value('請將P03更新為已做30分鐘、剩餘45分鐘').run()
    assert not app.error and not app.exception
    assert len(app.session_state['messages'])==2
    app.chat_input[0].set_value('那還需要多久？').run()
    assert len(app.session_state['messages'])==4
    reopened=AppTest.from_file(str(ROOT/'app.py'),default_timeout=25).run()
    assert len(reopened.session_state['messages'])==4
    assert reopened.session_state['dialogue_focus']==focus
    state,_=call_mcp(Settings(),'planning_state')
    assert next(t for t in state['tasks'] if t['task_id']=='P03')['remaining_minutes']==45


def test_invalid_dialogue_focus_prevents_every_proposed_write():
    class Model:
        def complete(self,messages,*,response_schema=None):
            return Completion(json.dumps({'calls':[],'reply':'完成','actions':[
                {'tool':'set_task_status','arguments':{'task_id':'P03','status':'done'}}],
                'focus_action':'replace','focus':{'candidates':[{'type':'task','course_id':None,'entity_id':'MISSING'}],'confirmed':True}}),'fixture',{})
    s=Settings()
    before,_=call_mcp(s,'planning_state')
    with pytest.raises(ModelError,match='焦點'):
        create_backend(s,client=Model()).answer(AnswerRequest('請標記P03已完成',s.student_id,s.reference_time))
    after,_=call_mcp(s,'planning_state')
    assert after==before


def test_failed_answer_retry_is_idempotent_but_identical_command_in_new_room_is_new(monkeypatch):
    import tronclass.llm
    class Model:
        failed=False
        def complete(self,messages,*,response_schema=None):
            if response_schema:
                return Completion(json.dumps({'calls':[{'tool':'personal_tasks','course_id':None}],'reply':'','actions':[{'tool':'add_personal_task','arguments':
                    dict(title='今晚閱讀',estimated_minutes=30,importance=2,deadline=None,source='personal',dependencies=[],course_id=None,goal_ids=[])}],
                    'focus_action':'clear','focus':{'candidates':[],'confirmed':False}}),'fixture',{})
            if not self.failed:
                self.failed=True
                raise ModelError('模擬服務失敗')
            return Completion('已新增今晚閱讀。','fixture',{})
    model=Model()
    monkeypatch.setenv('OLLAMA_MODEL','fixture')
    monkeypatch.setattr(tronclass.llm,'create_model_client',lambda *args,**kwargs:model)
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=25).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    question='請新增今晚閱讀任務，預估30分鐘'
    app.chat_input[0].set_value(question).run()
    assert any('已保存' in e.value for e in app.error)
    app.run()
    button(app,'重新送出上一題').click().run()
    assert not app.error and not app.exception
    state,_=call_mcp(Settings(),'planning_state')
    assert len([t for t in state['tasks'] if t['title']=='今晚閱讀'])==1
    button(app,'新增聊天室').click().run()
    app.chat_input[0].set_value(question).run()
    state,_=call_mcp(Settings(),'planning_state')
    assert len([t for t in state['tasks'] if t['title']=='今晚閱讀'])==2
