"""Homework questions stay read-only and retain evidence-grounded model answers."""
import pytest
from tronclass.learning_actions import mutation_requested
from scripted_model import Scripted, approve, ask, plan

@pytest.mark.parametrize('question', [
    '我要完成甚麼作業', '我要完成什麼作業', '我今天要完成哪些作業',
    '我還有什麼作業要完成', '我需要做哪些作業', '請告訴我有哪些作業尚未完成',
])
def test_homework_lookup_is_not_a_write(question):
    assert not mutation_requested(question)

@pytest.mark.parametrize('question', [
    '請把整理小組報告資料標記完成', '我完成整理小組報告資料了',
    '我要新增一項作業待辦', '請把整理小組報告資料標記完成，再告訴我還有哪些作業',
])
def test_real_edits_still_require_write_guards(question):
    assert mutation_requested(question)

@pytest.mark.review_agent
def test_lookup_never_loads_write_context_and_includes_calendar_reference():
    model = Scripted([plan([{'tool':'course_work','course_id':None}])],
                     [approve(), approve()], ['請參考本輪作業與官方公告。'])
    result = ask(model, '我要完成甚麼作業')
    assert result.metadata['review_policy']['plan']['reason'] != 'write_request'
    tools = [x['tool'] for x in result.metadata['collaboration'] if x['tool']]
    assert 'planning_state' not in tools
    assert tools.count('course_work') == 1
    planning = model.requests[0][0]['content']
    assert 'write_tools' not in planning and '"actions"' not in planning
    context = model.requests[2][0]['content']
    assert 'calendar_reference' in context
    assert '2026-10-30' in context and '2026-11-01' in context
    assert result.metadata['updates'] == []
