import asyncio
import pytest
from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import ModelError

class Forbidden:
    def complete(self,*args,**kwargs): raise AssertionError('No model call allowed')



@pytest.mark.parametrize('question', ['早安，我今天要完成什麼作業呢？', '早安！請問今天要完成哪些作業啊？', '我今天要完成什麼作業', '我今天應該完成什麼？', '我什麼作業需要完成的？',
                                     '我還有哪些作業沒交？', '我要完成甚麼作業'])
def test_pending_list_uses_local_evidence(question):
    settings = Settings(direct_course_queries=True)
    result = create_backend(settings, client=Forbidden()).answer(
        AnswerRequest(question, settings.student_id, settings.reference_time))
    assert not result.metadata['model_called'] and result.metadata['mcp_called']
    tools = result.metadata['mcp']['executed_tools']
    assert [r['tool'] for r in result.metadata['tool_results']] == tools
    assert tools == ['courses', 'course_work'] + (['task_plan'] if '今天' in question else [])
    assert ('今日個人安排' in result.answer) == ('今天' in question)
    assert '未繳 8' in result.answer and '已逾期' in result.answer
    assert '11-05 13:40' in result.answer and '紙本繳交' in result.answer
    assert '11/13' in result.answer and '第 12 週' in result.answer
    assert '11-05 23:59' not in result.answer
    assert any(s['id'] == 'C02-HW3' for s in result.sources)


@pytest.mark.parametrize('question', ['我還有什麼課程', '請問我目前有哪些課？', '我的課程有哪些'])
def test_course_variants(question):
    settings = Settings(direct_course_queries=True)
    result = create_backend(settings, client=Forbidden()).answer(
        AnswerRequest(question, settings.student_id, settings.reference_time))
    assert '資料結構' in result.answer


@pytest.mark.parametrize('question', ['早安，我今天要完成什麼作業呢？順便更新進度', '早安', '我今天要完成什麼作業，請排時間', '我完成作業了', '我今天有哪些課', '那門課有哪些作業'])
def test_specific_or_mixed_requests_are_not_global_lists(question):
    from tronclass.direct_query import direct_course_lookup
    settings = Settings()
    assert asyncio.run(direct_course_lookup(question, [], None, settings.reference_time)) is None


def test_unavailable_mcp_never_falls_back_to_local_records():
    class Down:
        def gateway(self, settings):
            raise ModelError('MCP offline')
    settings = Settings(direct_course_queries=True)
    with pytest.raises(ModelError, match='MCP offline'):
        create_backend(settings, client=Forbidden(), mcp_host=Down()).answer(
            AnswerRequest('我有哪些課程？', settings.student_id, settings.reference_time))

@pytest.mark.parametrize('question,expected', [('我有哪些課程？','資料結構'),('資料結構的教室在哪裡？','理工大樓 301'),('資料結構的授課老師是誰？','林志明')])
def test_exact_course_lookup_uses_mcp_without_model(question,expected):
    settings=Settings(direct_course_queries=True)
    result=create_backend(settings,client=Forbidden()).answer(AnswerRequest(question,settings.student_id,settings.reference_time))
    assert expected in result.answer
    assert result.metadata['model_called'] is False and result.metadata['mcp_called'] is True
    assert result.metadata['route']=='direct_course_lookup'
    assert result.metadata['usage'] is None and result.tool_calls[0]['tool']=='courses'
    assert result.sources

@pytest.mark.parametrize('question',['那教室呢？','比較資料結構和統計學教室','資料結構作業三什麼時候截止？','資料結構的教室在哪裡？順便新增待辦','早安'])
def test_ambiguous_compound_deadline_and_greetings_keep_full_flow(question):
    from tronclass.direct_query import direct_course_lookup
    settings=Settings()
    assert asyncio.run(direct_course_lookup(question, [], None, settings.reference_time)) is None

def test_direct_lookup_keeps_student_isolation():
    settings=Settings(direct_course_queries=True,student_id='not-a-student')
    with pytest.raises(ModelError):
        create_backend(settings,client=Forbidden()).answer(AnswerRequest('我有哪些課程？',settings.student_id,settings.reference_time))


def test_room_change_notice_preserves_model_evidence_reconciliation(monkeypatch):
    from tronclass.direct_query import direct_course_lookup
    class Reader:
        async def call(self, name, args):
            assert name == 'announcements'
            return {'records':[{'title':'教室異動','content':'上課地點改為另一間教室。'}]}
    rows = [{'course_id':'C01','name':'資料結構'}]
    assert asyncio.run(direct_course_lookup('資料結構的教室在哪裡？', rows, Reader(), Settings().reference_time)) is None


def test_unscoped_followup_keeps_history():
    from tronclass.direct_query import direct_course_lookup
    history = [{"role": "user", "content": "只看明天的統計學"}]
    assert asyncio.run(direct_course_lookup("我需要完成甚麼", [], None, Settings().reference_time,
                                            history=history)) is None


@pytest.mark.parametrize("question,expected", [
    ("請問資料結構在哪上課？", "理工大樓 301"),
    ("資料結構是誰教的呀", "林志明"),
    ("資料結構在哪間教室", "理工大樓 301"),
])
def test_course_detail_variants(question, expected):
    s = Settings(direct_course_queries=True)
    result = create_backend(s, client=Forbidden()).answer(AnswerRequest(question, s.student_id, s.reference_time))
    assert expected in result.answer and result.metadata["model_calls"] == 0
