import json

import pytest

from scripted_model import Scripted, plan, ask
from tronclass.llm import Completion, ModelError
from tronclass.conversations import ConversationRepository


@pytest.mark.review_agent
def test_timeout_keeps_metrics_without_saving_prompts_or_poisoning_history(tmp_path):
    query = plan([{'tool':'grade_overview', 'course_id':None}])
    model = Scripted([Completion(json.dumps(query),'fixture',{'usage':{'prompt_tokens':41,'completion_tokens':8}})],
                     [ModelError('HTTP 408 PRIVATE_TEXT')], [ModelError('HTTP 408 PRIVATE_TEXT')])
    with pytest.raises(ModelError) as caught:
        ask(model, '根據分數反推期末複習優先順序 PRIVATE_TEXT')
    data = caught.value.diagnostics
    assert 'PRIVATE_TEXT' not in json.dumps(data)
    assert 'grade_overview' in data['executed_tools']
    assert data['stages'][0]['prompt_tokens']==41
    assert data['stages'][-1]['prompt_tokens'] is None
    assert data['stages'][-1]['stage']=='answering'
    assert data['stages'][-1]['input_characters']>0
    assert data['stages'][1]['http_status']==data['stages'][2]['http_status']==408
    assert model.kinds == ['plan','review','answer']
    assert data['context_characters'] > 0
    repo = ConversationRepository(tmp_path/'chat.sqlite','demo','student')
    room = repo.create()
    repo.save_failure(room['id'],room['revision'],data)
    repo = ConversationRepository(tmp_path/'chat.sqlite','demo','student')
    assert repo.load(room['id'])['messages']==[]
    assert repo.load(room['id'])['failures'][0]['diagnostics']==data
    assert repo.create()['failures']==[]
    repo.clear(room['id'],room['revision'])
    assert repo.load(room['id'])['failures']==[]
