from datetime import date
import pytest

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.read_request import extract
from scripted_model import Scripted, ask, approve, plan


@pytest.mark.parametrize('period,start,end', [
    ('這半個月內','2026-10-31','2026-11-14'),
    ('接下來十五天','2026-10-31','2026-11-14'),
    ('未來兩週','2026-10-31','2026-11-13'),
    ('7天內','2026-10-31','2026-11-06'),
    ('本月','2026-10-01','2026-10-31'),
    ('下個月','2026-11-01','2026-11-30'),
    ('這禮拜','2026-10-26','2026-11-01'),
    ('11/1到11/12','2026-11-01','2026-11-12'),
    ('11月1日至11月12日','2026-11-01','2026-11-12'),
    ('接下來一個月','2026-10-31','2026-11-30'),
])
def test_period_independent_of_completion_intent(period,start,end):
    s=Settings(direct_course_queries=True,auto_thinking=True)
    result=create_backend(s,client=Scripted()).answer(AnswerRequest(
        f'我在{period}都要完成什麼',s.student_id,s.reference_time))
    route=result.metadata['local_routing']
    assert (route['start'],route['end'])==(start,end)
    assert result.metadata['model_calls']==0
    assert result.metadata['mcp']['executed_tools']==['courses','course_work','personal_tasks']
    if period=='這半個月內':
        assert '2026-11-13 12:00' in result.answer and 'A04' in result.answer
        assert '11-06 23:59' not in result.answer
        assert '等待組員回傳訪談紀錄（等待中）' in result.answer
        assert '統計學｜期中報告初稿' in result.answer
        assert result.answer.index('完成資料結構練習') < result.answer.index('製作小組報告投影片')
        assert '期中報告定稿' not in result.answer and '心得報告二' not in result.answer


def test_period_edges_and_unsupported_requests():
    from tronclass.direct_query import direct_course_lookup
    import asyncio
    assert extract('下個月有哪些作業',date(2028,1,31)).end==date(2028,2,29)
    assert extract('未來三天要做什麼',date(2026,12,31)).end==date(2027,1,2)
    for q in ['未來兩週標記完成','這半個月和下個月要做什麼','三天後要交什麼作業',
              '未來0天要做什麼','未來三天只列統計學作業','下個月不要列報告','11/12到11/1要完成什麼',
              '這週末要做什麼','未來一週半要做什麼','未來兩週內要做什麼並存檔']:
        assert asyncio.run(direct_course_lookup(q,[],None,Settings().reference_time)) is None


def test_corrected_date_requires_unique_year_in_course():
    from tronclass.homework_facts import unique_course_year
    course = dict(start_date='2026-08-01', end_date='2027-02-01')
    assert unique_course_year(course,1,15)==2027
    assert unique_course_year(course,5,15) is None
    assert unique_course_year(dict(course,end_date='2028-02-01'),1,15) is None
    assert unique_course_year({},11,13) is None


def test_grade_references_do_not_hide_conflicting_values():
    from tronclass.evidence_compaction import compact_course_evidence
    item = dict(course_id='X',grade_item_id='G',score=80)
    raw = [dict(tool='student_grade_items',records=[item]),
           dict(tool='grade_overview',records=[dict(course_id='X',items=[
               dict(item,score=75),dict(item,calculation='80 × 10%')])])]
    items = compact_course_evidence(raw)['tool_results'][1]['records'][0]['items']
    assert items[0]['score']==75
    assert items[1]==dict(grade_item_ref='tool_results[0].records[0]',calculation='80 × 10%')
    assert raw[1]['records'][0]['items'][1]['score']==80


@pytest.mark.review_agent
def test_midterm_fallback_is_reviewed_and_not_a_diagnosis():
    calls=[{'tool':name,'course_id':None} for name in ('student_grade_items','grade_overview','learning_profile')]
    model=Scripted([plan(calls)],[approve(),approve()],['目前沒有可比較的期中考成績。'])
    result=ask(model,'請根據我的最弱項，就是期中考試的最弱項科目，提供我這個我最應該複習的科目，以及建議我怎麼複習。')
    assert model.kinds==['plan','review','answer','review']
    assert '統計學' in result.answer and '機率分配' in result.answer and '80 分' in result.answer
    assert '點名' not in result.answer and '平時測驗' in result.answer
    assert '機率分配' in model.requests[-1][0]['content']
    assert 'grade_item_ref' in model.requests[-2][0]['content']


@pytest.mark.review_agent
def test_no_duplicate_study_advice_when_the_answer_already_gives_it():
    answer = '平時測驗最低的是統計學的機率分配，80 分。建議先重做錯題，隔天再練習。'
    model=Scripted([plan([dict(tool='student_grade_items',course_id=None)])],
                   [approve(),approve()],[answer])
    result=ask(model,'根據期中考成績推薦我怎麼複習')
    assert result.answer.count('機率分配')==1
    assert '重做錯題' in result.answer


def test_study_evidence_excludes_unpublished_and_ties():
    from tronclass.study_evidence import study_note
    courses=[dict(course_id=x,name=x) for x in ('A','B')]
    rows=[dict(course_id=x,grade_item_id=x,title='測驗'+x,source_type='quiz',
               score_published=1,score=70) for x in ('A','B')]
    tools=[dict(tool='student_grade_items',records=rows)]
    assert not study_note('依照成績推薦複習科目',tools,courses)
    rows[0]['score_published']=0
    assert not study_note('依照成績推薦複習科目',tools,courses)
    rows[0].update(score_published=1,score=65)
    assert not study_note('只能根據期中考成績建議怎麼複習',tools,courses)
    assert not study_note('列出成績',tools,courses)


@pytest.mark.review_agent
def test_quiz_score_cannot_be_relabelled_as_exam_even_if_reviewer_approves():
    model=Scripted([plan([dict(tool='student_grade_items',course_id=None)])],
                   [approve(),approve()],['統計學期中考成績為80分。']*2)
    result=ask(model,'根據期中考成績推薦我怎麼複習')
    assert '已攔截' in result.answer
    assert '統計學期中考成績為80分' not in result.answer
    assert model.kinds==['plan','review','answer','review','answer']


@pytest.mark.parametrize('claim',['| 公告 | 無相關期中考公告 |','查無期中考公告。','公告欄沒有相關資料。'])
def test_unqueried_announcements_are_not_negative_evidence(claim):
    from tronclass.answer_check import check_answer, evidence_facts
    facts=evidence_facts([{'tool':'learning_profile','records':[]}])
    assert any(p['code']=='unqueried_source' for p in check_answer(claim,facts))
    assert not check_answer('未查詢公告，請查看課程公告。',facts)
    assert not check_answer('本輪未取得公告資料，無法判斷。',facts)
    assert not check_answer(claim,evidence_facts([{'tool':'announcements','records':[]}]))
