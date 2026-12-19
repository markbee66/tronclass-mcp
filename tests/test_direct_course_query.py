from dataclasses import replace
import pytest
from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.database import CourseRepository, DataError

class Forbidden:
    def complete(self,*args,**kwargs): raise AssertionError('No model call allowed')
    def gateway(self,*args,**kwargs): raise AssertionError('No MCP call allowed')

@pytest.mark.parametrize('question,expected', [('我有哪些課程？','資料結構'),('資料結構的教室在哪裡？','理工大樓 301'),('資料結構的授課老師是誰？','林志明')])
def test_exact_course_lookup_uses_neither_model_nor_mcp(question,expected):
    settings=Settings(direct_course_queries=True)
    result=create_backend(settings,client=Forbidden(),mcp_host=Forbidden()).answer(AnswerRequest(question,settings.student_id,settings.reference_time))
    assert expected in result.answer
    assert result.metadata['model_called'] is False and result.metadata['mcp_called'] is False
    assert result.metadata['route']=='direct_course_lookup'
    assert result.metadata['usage'] is None and result.tool_calls==[]
    assert result.sources

@pytest.mark.parametrize('question',['那教室呢？','比較資料結構和統計學教室','資料結構作業三什麼時候截止？','資料結構的教室在哪裡？順便新增待辦','早安'])
def test_ambiguous_compound_deadline_and_greetings_keep_full_flow(question):
    from tronclass.direct_query import direct_course_lookup
    settings=Settings()
    assert direct_course_lookup(question,CourseRepository(settings.db_path),settings.student_id) is None

def test_direct_lookup_keeps_student_isolation():
    settings=Settings(direct_course_queries=True,student_id='not-a-student')
    with pytest.raises(DataError,match='學生'):
        create_backend(settings,client=Forbidden(),mcp_host=Forbidden()).answer(AnswerRequest('我有哪些課程？',settings.student_id,settings.reference_time))


def test_room_change_notice_preserves_model_evidence_reconciliation(monkeypatch):
    from tronclass.direct_query import direct_course_lookup
    settings=Settings(); repo=CourseRepository(settings.db_path)
    original=repo.course_records
    def records(student, course, section):
        if section=='announcements':
            return [{'title':'教室異動','content':'上課地點改為另一間教室。'}]
        return original(student,course,section)
    monkeypatch.setattr(repo,'course_records',records)
    assert direct_course_lookup('資料結構的教室在哪裡？',repo,settings.student_id) is None
