import asyncio
from datetime import date

import pytest
from scripted_model import Scripted, approve, plan
from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.direct_query import direct_course_lookup
from tronclass.factory import create_backend
from tronclass.learning_actions import mutation_requested
from tronclass.read_request import extract
from tronclass import semantic


@pytest.mark.parametrize('q,include', [('這周我還有哪些報告得趕完',True),('下週有哪些報告得交',False)])
def test_bounded_embeddings_keep_category_and_time_outside_the_model(q,include):
    if not semantic.available():
        pytest.skip('Optional local encoder missing')
    request=extract(q,date(2026,10,31))
    assert request.lookup.semantic['model']=='bge-small-zh-v1.5'
    assert request.lookup.category=='報告' and request.lookup.include_tasks is include
    assert request.end==date(2026,11,1 if include else 8)
    assert not mutation_requested(q,scope=request)


def test_encoder_failure_cannot_enable_writes_or_drop_scope(monkeypatch,tmp_path):
    monkeypatch.setattr(semantic,'BASE',tmp_path)
    q='幫我找這周要完成的報告'
    assert not mutation_requested(q)
    assert extract(q,date(2026,10,31)).lookup.category=='報告'
    assert extract('這週有哪些報告得交',date(2026,10,31)).lookup is None
    assert mutation_requested(q+'並標記完成')


def test_an_injected_action_cannot_override_the_read_contract():
    from tronclass.learning_actions import parse_actions
    from tronclass.llm import ModelError
    with pytest.raises(ModelError,match='沒有明確'):
        parse_actions('{"actions":[{"tool":"update_task_progress"}]}','幫我找這周要完成的報告',{})


@pytest.mark.parametrize('q', [
    '幫我找這周要完成的報告', '請替我查一下本週要完成的報告',
    '麻煩你幫我列出這禮拜需要做的報告', '這星期幫我搜尋要完成的報告',
    '我想知道這週有哪些報告需要完成', '可以幫我找出這週要完成的報告嗎？',
])
def test_read_envelope_keeps_scope_and_never_loads_write_state(q):
    assert not mutation_requested(q)
    s=Settings(direct_course_queries=True)
    result=create_backend(s, client=Scripted()).answer(AnswerRequest(q,s.student_id,s.reference_time))
    assert result.metadata['model_calls']==0
    assert result.metadata['mcp']['executed_tools']==['courses','course_work','personal_tasks']
    assert '心得報告二' in result.answer and '製作小組報告投影片' in result.answer
    assert '假設檢定' not in result.answer and '期中報告初稿' not in result.answer


@pytest.mark.parametrize('q', [
    '幫我找這周要完成的報告並標記完成','請替我新增這週要完成的報告',
    '幫我把這週要完成的報告標記完成','幫我完成整理小組報告資料',
])
def test_mixed_or_actual_write_is_not_a_lookup(q):
    assert mutation_requested(q)
    assert asyncio.run(direct_course_lookup(q,[],None,Settings().reference_time)) is None


@pytest.mark.parametrize('q', ['只找這周要完成的統計學報告','幫我找這週不必交的報告',
                               '幫我找這週要完成的報告和測驗','幫我找這週要完成的報告並翻譯'])
def test_constraints_are_not_discarded(q):
    assert asyncio.run(direct_course_lookup(q,[],None,Settings().reference_time)) is None


@pytest.mark.review_agent
def test_model_path_and_local_path_agree_about_read_only():
    model=Scripted([plan([dict(tool='course_work',course_id=None)])],
                   [approve(),approve()],['請查閱課程作業。'])
    s=Settings(direct_course_queries=False)
    result=create_backend(s,client=model).answer(AnswerRequest('幫我找這周要完成的報告',s.student_id,s.reference_time))
    assert 'planning_state' not in result.metadata['mcp']['executed_tools']
    assert 'write_tools' not in model.requests[0][0]['content']


@pytest.mark.review_agent
@pytest.mark.parametrize('auto,levels',[(True,['low','low','off','low']),(False,['low']*4)])
def test_evidence_based_draft_preserves_independent_review(auto,levels):
    s=Settings(model='qwen3.8:27b',auto_thinking=auto,thinking='low')
    model=Scripted([plan([dict(tool='student_grade_items',course_id=None)])],
                   [approve(),approve()],['未查到公布的期中考分數。'])
    result=create_backend(s,client=model).answer(AnswerRequest('根據期中考成績建議我怎麼複習',s.student_id,s.reference_time))
    assert [x['thinking'] for x in result.metadata['stages']]==levels
    assert model.kinds==['plan','review','answer','review']
    assert '機率分配' in result.answer and '80 分' in result.answer
