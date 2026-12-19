from dataclasses import replace
import pytest
from tronclass.config import Settings, DEFAULT_WORKERS_MODEL
from tronclass.contracts import AnswerRequest

@pytest.mark.parametrize('model,expected', [(DEFAULT_WORKERS_MODEL,'low'),('@cf/zai-org/glm-4.7-flash','off')])
def test_simple_lookup_maps_to_supported_model_level_without_a_classifier(model, expected):
    from tronclass.thinking_policy import recommend_thinking
    settings=Settings(provider='cloudflare_workers', model=model)
    advice=recommend_thinking(settings, '資料結構的教室在哪裡？')
    assert advice['supported'] and advice['recommended'] == expected
    assert advice['classifier_model_calls'] == 0

@pytest.mark.parametrize('model,expected', [(DEFAULT_WORKERS_MODEL,'xhigh'),('@cf/zai-org/glm-4.7-flash','on')])
def test_complex_work_keeps_reasoning(model,expected):
    from tronclass.thinking_policy import recommend_thinking
    assert recommend_thinking(Settings(provider='cloudflare_workers',model=model), '比較所有課程並分析期限衝突，重新規劃')['recommended']==expected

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
    assert client.observed==['low','low']
    assert result.metadata['thinking']=='low'
    assert result.metadata['thinking_advice']['applied'] is True
    assert result.metadata['model_calls']==2


from tests.test_llm import model_server

@pytest.mark.parametrize('provider,model,profile,field,value', [
    ('cloudflare_workers',DEFAULT_WORKERS_MODEL,'','reasoning_effort','low'),
    ('cloudflare_workers','@cf/zai-org/glm-4.7-flash','','chat_template_kwargs',{'enable_thinking':False}),
    ('ollama','custom-alias','qwen3.8-27b','reasoning_effort','low'),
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
    assert payloads[0]['stream'] is False
    assert result.metadata['thinking_advice']['applied'] is True
    assert client.settings is settings and client.settings.thinking=='default'
