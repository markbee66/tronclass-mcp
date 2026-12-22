from dataclasses import replace
import pytest
from tronclass.config import Settings, DEFAULT_WORKERS_MODEL, REMOTE_OLLAMA_MODEL, REMOTE_OLLAMA_THINKING_PROFILE
from tronclass.contracts import AnswerRequest

@pytest.mark.parametrize('model,expected', [(DEFAULT_WORKERS_MODEL,'off'),('@cf/zai-org/glm-4.7-flash','off')])
def test_simple_lookup_maps_to_supported_model_level_without_a_classifier(model, expected):
    from tronclass.thinking_policy import recommend_thinking
    settings=Settings(provider='cloudflare_workers', model=model)
    advice=recommend_thinking(settings, '資料結構的教室在哪裡？')
    assert advice['supported'] and advice['recommended'] == expected
    assert advice['classifier_model_calls'] == 0

@pytest.mark.parametrize('model,expected', [(DEFAULT_WORKERS_MODEL,'medium'),('@cf/zai-org/glm-4.7-flash','on')])
def test_complex_work_keeps_reasoning(model,expected):
    from tronclass.thinking_policy import recommend_thinking
    assert recommend_thinking(Settings(provider='cloudflare_workers',model=model), '比較所有課程並分析期限衝突，重新規劃')['recommended']==expected


@pytest.mark.parametrize('q', ['二加二', '請計算 19×7', '幫我更新進度', '那明天呢', '分析是什麼意思',
                               '怎麼規劃', '請列出三門課並依日期排序', '這個呢？', '解釋什麼是數學證明'])
def test_routine_tasks_stay_low_even_with_history(q):
    from tronclass.thinking_policy import recommend_thinking
    for model,level in [(DEFAULT_WORKERS_MODEL,'off'),('@cf/zai-org/glm-4.7-flash','off')]:
        settings = Settings(provider='cloudflare_workers', model=model)
        assert recommend_thinking(settings,q,[{'role':'user','content':'先前有複雜分析'}])['recommended']==level


@pytest.mark.review_agent
@pytest.mark.parametrize('auto,expected', [(True,['off','off','on','off']), (False,['on']*4)])
def test_stage_effort_respects_manual_override(auto,expected):
    from scripted_model import Scripted, plan, approve
    from tronclass.factory import create_backend
    class Observed(Scripted):
        def complete(self,*args,**kwargs):
            self.observed.append(self.settings.thinking)
            return super().complete(*args,**kwargs)
    s=Settings(provider='cloudflare_workers',model='@cf/zai-org/glm-4.7-flash',auto_thinking=auto,thinking='on')
    client=Observed([plan([{'tool':'grade_overview','course_id':None}])],[approve(),approve()],['依成績建議複習。'])
    client.settings=s
    client.observed=[]
    result=create_backend(s,client=client).answer(AnswerRequest('根據各科成績反推期末考應該優先念什麼',s.student_id,s.reference_time))
    assert client.observed == expected
    assert [row['thinking'] for row in result.metadata['stages']]==expected

def test_qwen_single_reasoning_signal_uses_low():
    from tronclass.thinking_policy import recommend_thinking
    settings=Settings(provider='cloudflare_workers',model=DEFAULT_WORKERS_MODEL)
    assert recommend_thinking(settings,'比較這兩門課')['recommended']=='low'


def test_unknown_remote_alias_requires_an_explicit_profile():
    from tronclass.thinking_policy import recommend_thinking
    settings=Settings(model='tronclass-system1:latest')
    assert not recommend_thinking(settings,'你好')['supported']
    assert recommend_thinking(replace(settings,thinking_profile='qwen3.8-27b'),'你好')['supported']

def test_manual_setting_is_preserved_and_auto_does_not_mutate_shared_client():
    from scripted_model import Scripted, plan
    from tronclass.factory import create_backend
    from tronclass.llm import Completion
    class Measured(Scripted):
        def complete(self,*args,**kwargs):
            self.observed.append(self.settings.thinking)
            return super().complete(*args,**kwargs)
    settings=Settings(model='qwen3.8:27b',thinking='medium',auto_thinking=True)
    client=Measured([plan([{'tool':'courses','course_id':'C01'}])],answers=['請參考課程資料。'])
    client.settings=settings;client.observed=[]
    result=create_backend(settings,client=client).answer(AnswerRequest('資料結構的教室在哪裡？',settings.student_id,settings.reference_time))
    assert client.settings.thinking=='medium'
    assert client.observed==['off','off']
    assert result.metadata['thinking']=='off'
    assert result.metadata['thinking_advice']['applied'] is True
    assert result.metadata['model_calls']==2


from tests.test_llm import model_server

@pytest.mark.parametrize('provider,model,profile,field,value', [
    ('cloudflare_workers',DEFAULT_WORKERS_MODEL,'','chat_template_kwargs',{'enable_thinking':False}),
    ('cloudflare_workers','@cf/zai-org/glm-4.7-flash','','chat_template_kwargs',{'enable_thinking':False}),
    ('ollama',REMOTE_OLLAMA_MODEL,REMOTE_OLLAMA_THINKING_PROFILE,'reasoning_effort','none'),
    ('ollama','custom-alias','qwen3.8-27b','reasoning_effort','none'),
    ('ollama','custom-alias','glm-4.7-flash','reasoning_effort','none'),
])
def test_auto_selection_reaches_real_adapter_with_one_fake_http_request(model_server,provider,model,profile,field,value):
    from tronclass.llm import create_model_client
    from tronclass.factory import create_backend
    url,state=model_server
    settings=Settings(provider=provider,model=model,base_url=url,thinking_profile=profile,auto_thinking=True)
    client=create_model_client(settings,api_key='fake-key')
    result=create_backend(settings,'system1',client=client).answer(AnswerRequest('早安',settings.student_id,settings.reference_time))
    payloads=[p for _,p in state['requests'] if p is not None]
    assert len(payloads)==1 and payloads[0][field]==value
    if field == 'chat_template_kwargs':
        assert 'reasoning_effort' not in payloads[0]
    assert payloads[0]['stream'] is False
    assert result.metadata['thinking_advice']['applied'] is True
    assert client.settings is settings and client.settings.thinking=='default'
