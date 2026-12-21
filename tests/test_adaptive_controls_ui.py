from streamlit.testing.v1 import AppTest
from tronclass.config import ROOT
from scripted_model import Scripted, plan


def test_direct_lookup_can_be_enabled_without_a_model_connection(monkeypatch):
    import tronclass.llm
    class Forbidden:
        def complete(self,*args,**kwargs): raise AssertionError('No model request allowed')
    monkeypatch.setattr(tronclass.llm,'create_model_client',lambda *args,**kwargs: Forbidden())
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=20).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    assert not any(x.key in {'direct_course_queries','auto_thinking'} for x in app.checkbox)
    assert not app.chat_input[0].disabled
    app.chat_input[0].set_value('我有哪些課程？').run()
    assert not app.exception
    result=app.session_state['records'][-1]['result']
    assert result['metadata']['model_called'] is False
    assert result['metadata']['mcp_called'] is True
    assert '資料結構' in result['answer']
    assert any('程式直接查詢' in x.value for x in app.caption)
    app.chat_input[0].set_value('早安，我今天要完成什麼作業呢？').run()
    assert not app.exception
    result = app.session_state['records'][-1]['result']
    assert result['metadata']['model_called'] is False
    assert '未繳 8' in result['answer']
    assert '今日個人安排' in result['answer']
    assert result['metadata']['mcp']['executed_tools'] == ['courses', 'course_work', 'task_plan']


def test_auto_thinking_control_applies_per_turn_and_displays_saved_advice(monkeypatch):
    import tronclass.llm
    observed=[]
    class Model(Scripted):
        def __init__(self,settings):
            super().__init__([plan([{'tool':'courses','course_id':'C01'}])],answers=['資料結構的教室請參考課程紀錄。'])
            self.settings=settings
        def complete(self,*args,**kwargs):
            observed.append(self.settings.thinking)
            return super().complete(*args,**kwargs)
    monkeypatch.setenv('OLLAMA_MODEL','qwen3.8:27b')
    monkeypatch.setattr(tronclass.llm,'create_model_client',lambda settings,**kwargs: Model(settings))
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=20).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    assert not any(x.key in {'direct_course_queries','auto_thinking'} for x in app.checkbox)
    app.chat_input[0].set_value('資料結構的助教是誰？').run()
    assert not app.exception
    assert observed==['low','low']
    result=app.session_state['records'][-1]['result']
    assert result['metadata']['thinking_advice']['applied'] is True
    assert any('思考建議' in x.value for x in app.caption)


def test_missing_connection_allows_direct_lookup_but_blocks_model_questions(monkeypatch):
    import tronclass.llm
    calls=[]
    class Forbidden:
        def complete(self,*args,**kwargs):
            calls.append(1)
            raise AssertionError('No unconfigured model request allowed')
    monkeypatch.setattr(tronclass.llm,'create_model_client',lambda *args,**kwargs: Forbidden())
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=20).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    app.chat_input[0].set_value('請比較所有課程的期限與學習負擔').run()
    assert not app.exception and not calls
    assert any('這個問題需要模型' in x.value for x in app.warning)
    assert not app.session_state['records']
