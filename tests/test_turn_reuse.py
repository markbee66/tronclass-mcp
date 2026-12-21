import pytest
from scripted_model import Scripted, approve, ask, plan
from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend

pytestmark = pytest.mark.review_agent


def test_reuse_preserves_review_evidence_and_scope():
    calls = [{'tool': tool, 'course_id': None} for tool in ('courses','assignments','announcements')]
    model = Scripted([plan(calls)], [approve(), approve()], ['依課程公告整理。'])
    result = ask(model, '比較各課作業與公告')
    assert result.metadata['mcp']['executed_tools'] == ['courses','assignments','personal_tasks','announcements']
    assert result.metadata['execution_context']['reused_tools'] == ['courses','assignments']
    assert [s['tool'] for s in result.metadata['timing']['tool_seconds']] == result.metadata['mcp']['executed_tools']
    assert model.kinds == ['plan','review','answer','review']
    for messages in model.requests[2:]:
        text = messages[0]['content']
        assert 'A04' in text and 'official_announcements_from' in text
        assert 'future_capacity' not in text
    assert result.metadata['tool_results'][1]['official_announcements']


def test_filtered_request_does_not_reuse_global_result():
    model = Scripted([plan([{'tool':'assignments','course_id':'C01'}])], [approve(),approve()], ['依資料整理。'])
    result = ask(model, '請分析資料結構的作業')
    assert result.metadata['mcp']['executed_tools'].count('assignments') == 2
    assert all(r['course_id']=='C01' for r in result.metadata['tool_results'][0]['records'])


def test_after_write_retrieves_current_tasks():
    action = {'tool':'update_personal_task','arguments':{'task_id':'P03','changes':{'remaining_minutes':45,'completed_minutes':30}}}
    model = Scripted([plan([{'tool':'personal_tasks','course_id':None}], actions=[action])],
                     [approve(),approve()], ['已查詢目前進度。'])
    result = ask(model, '請將 P03 更新為已做30分鐘、剩餘45分鐘，再列出待辦')
    assert result.metadata['mcp']['executed_tools'].count('personal_tasks') == 2
    assert next(t for t in result.metadata['tool_results'][0]['records'] if t['task_id']=='P03')['remaining_minutes']==45


def test_personal_list_without_generation():
    settings = Settings(direct_course_queries=True)
    result = create_backend(settings,client=Scripted()).answer(
        AnswerRequest('我的待辦有哪些？',settings.student_id,settings.reference_time))
    assert result.metadata['model_calls']==0
    assert '整理小組報告資料' in result.answer and '等待組員回傳訪談紀錄' in result.answer
    assert '閱讀課程公告' not in result.answer
