import asyncio
from datetime import date

import pytest

from tronclass.direct_query import direct_course_lookup
from tronclass.read_request import extract
from tronclass.config import Settings
from tronclass.factory import create_backend
from tronclass.contracts import AnswerRequest


class NoModel:
    def complete(self, *args, **kwargs):
        raise AssertionError('unexpected generation')


@pytest.mark.parametrize('provider,model,profile', [
    ('ollama','tronclass-system1:latest','qwen3.8-27b'),
    ('cloudflare_workers','@cf/zai-org/glm-4.7-flash',''),
])
@pytest.mark.parametrize('kind', ['報告','作業'])
def test_weekly_completion_routes_before_generation(provider, model, profile, kind):
    s = Settings(provider=provider, model=model, thinking_profile=profile,
                 auto_thinking=True, direct_course_queries=True)
    result = create_backend(s, client=NoModel()).answer(AnswerRequest(
        '你幫我看一下我這禮拜需要完成什麼'+kind, s.student_id, s.reference_time))
    assert result.metadata['model_calls'] == 0
    assert result.metadata['local_routing']['start'] == '2026-10-26'
    assert result.metadata['local_routing']['end'] == '2026-11-01'
    assert '心得報告二' in result.answer and '已逾期' in result.answer
    assert all(x not in result.answer for x in ['Lab 6','假設檢定','二元搜尋樹','期中報告定稿'])
    if kind == '報告':
        assert '整理小組報告資料' in result.answer
        assert all('報告' in src['title'] for src in result.sources)


def test_report_filter_survives_changing_dates(ask):
    result = ask('下週有哪些報告要交？')
    assert '心得報告二' not in result.answer and 'Lab 6' not in result.answer
    assert '2026-11-08' in result.answer
    result = ask('本週有哪些報告截止', '2026-11-25T09:00:00+08:00')
    assert '期中報告定稿' in result.answer and '監控社會' not in result.answer
    draft = ask('本週有哪些報告截止', '2026-11-10T09:00:00+08:00')
    assert '期中報告初稿' in draft.answer and '11/26' not in draft.answer
    assert '2026-11-12 23:59' in draft.answer


@pytest.mark.parametrize('q', ['這週幫我完成報告並標記完成','本週哪些報告不需要交',
                               '下週有哪些報告和作業要交','這週有哪些統計學報告'])
def test_report_filter_preserves_extra_conditions(q):
    assert asyncio.run(direct_course_lookup(q, [], None, Settings().reference_time)) is None


@pytest.fixture
def ask():
    settings = Settings(direct_course_queries=True)
    backend = create_backend(settings, client=NoModel())
    def run(question, ref=settings.reference_time):
        result = backend.answer(AnswerRequest(question, settings.student_id, ref))
        assert result.metadata['model_calls'] == 0
        assert result.metadata['mcp_called']
        return result
    return run


@pytest.mark.parametrize('when,expected', [
    ('今天','2026-10-31'), ('明天','2026-11-01'), ('後天','2026-11-02'),
    ('大後天','2026-11-03'), ('下星期四','2026-11-05'), ('下禮拜一','2026-11-02'),
    ('11月5日','2026-11-05'), ('2026-11-05','2026-11-05'), ('11/5','2026-11-05'),
])
def test_dates_are_independent_of_operation(ask, when, expected):
    for prompt, tool in [('早安，我{}要完成什麼作業呢？','task_plan'), ('{}幫我排讀書計畫','task_plan'),
                         ('我{}有多少可用時間','availability'), ('{}工作量排得完嗎','workload_overview')]:
        result = ask(prompt.format(when))
        assert result.tool_calls[-1]['tool'] == tool
        assert result.tool_calls[-1]['date'] == expected
        assert result.metadata['local_routing']['start'] == expected


def test_date_and_time_budget(ask):
    result = ask('今天我只有一小時，幫我安排讀書計畫')
    plan = result.metadata['tool_results'][-1]
    assert plan['time_budget_minutes'] == 60 and plan['total_minutes'] <= 60
    assert '以下是依已保存待辦產生的計畫' not in result.answer


def test_reference_rollover_and_week(ask):
    assert ask('後天幫我排讀書計畫','2026-12-31T09:00:00+08:00').tool_calls[-1]['date'] == '2027-01-02'
    assert extract('明天還有多少空檔',date(2028,2,28)).start == date(2028,2,29)
    this_week = ask('我這週要交的功課有哪些')
    assert '2026-11-01' in this_week.answer and 'Lab 6' not in this_week.answer
    result = ask('下星期有哪些作業到期')
    assert 'Lab 6' in result.answer and '紙本繳交' in result.answer
    assert 'AI 與勞動' not in result.answer
    assert '2026-11-02' in result.answer and '2026-11-08' in result.answer


def test_due_scope_and_no_slots(ask):
    result = ask('後天有哪些作業截止')
    assert 'Lab 6' in result.answer and '作業三：假設檢定' not in result.answer
    assert '期限待確認' in result.answer
    assert '沒有登錄' in ask('明天幫我排讀書計畫').answer


@pytest.mark.parametrize('q', ['明天和後天幫我排讀書計畫','2月30日我有多少可用時間',
    '後天幫我排讀書計畫並存檔','明天取消我的讀書計畫','明天不是後天有空嗎',
    '我今天完成了哪些作業','後天幫我排兩小時再新增待辦','上星期幫我排讀書計畫',
    '明天下午三點有空嗎','明天只有1二小時幫我排讀書計畫','明天排一二小時讀書計畫','下週一到週五有哪些作業到期','11/5統計學有哪些作業到期'])
def test_do_not_drop_conditions(q):
    assert asyncio.run(direct_course_lookup(q, [], None, Settings().reference_time)) is None


@pytest.mark.parametrize('limit', ['十一月中之前', '11月中以前', '11/15前', '2026-11-15之前'])
def test_homework_cutoff(ask, limit):
    result = ask(f'我{limit}要完成什麼作業')
    assert result.metadata['local_routing']['end'] == '2026-11-14'
    assert result.tool_calls[-1]['tool'] == 'course_work'
    assert 'Lab 6' in result.answer and '2026-11-14' in result.answer
    assert '已逾期' in result.answer


@pytest.mark.parametrize('q', ['十一月中之前幫我排讀書計畫', '十一月中之前和明天有哪些作業到期',
                               '十一月中之前幫我標記完成', '十三月中之前要完成什麼作業'])
def test_cutoff_does_not_discard_other_conditions(q):
    assert asyncio.run(direct_course_lookup(q, [], None, Settings().reference_time)) is None


@pytest.mark.parametrize('question', ['我需要在十一月中之前完成什麼', '在11/15前，我該做哪些事？',
                                      '我在11月中之前要處理哪些事情'])
def test_combined_cutoff(ask, question):
    result = ask(question)
    assert result.metadata['mcp']['executed_tools'] == ['courses', 'personal_tasks', 'course_work']
    assert '2026-10-31 21:00｜整理小組報告資料' in result.answer
    assert '等待組員回傳訪談紀錄' in result.answer and 'Lab 6' in result.answer
    assert '閱讀課程公告' not in result.answer.split('**個人待辦**')[-1]
    assert any(s['tool'] == 'personal_tasks' and s['id'] == 'P01' for s in result.sources)


@pytest.mark.review_agent
@pytest.mark.parametrize('replacement', ['reply', 'recall'])
def test_review_cannot_discard_fresh_queries(replacement):
    from scripted_model import Scripted, plan, revise, approve, ask, decisions
    original = plan([{'tool':'personal_tasks','course_id':None}, {'tool':'course_work','course_id':None}])
    revised = plan(reply='沒有保存的排程') if replacement == 'reply' else plan(recall_plan_ref=1)
    model = Scripted([original, revised], [revise('should_recall','請引用先前排程'), approve()],
                     ['請查看本次查得的待辦與作業。'])
    result = ask(model, '我需要在十一月中之前完成什麼')
    assert decisions(result, 'planner')[-1] == (2, 'rejected')
    assert result.tool_calls == original['calls']


@pytest.mark.parametrize('question', ['我想問你我今天有什麼課', '今天有課嗎？', '我今天有幾堂課',
                                      '今天的課表', '我今天有哪些課', '今天要上什麼課'])
def test_timetable_weekday_is_calculated(ask, question):
    result = ask(question)
    assert '2026-10-31（星期六）' in result.answer and '沒有' in result.answer
    assert result.metadata['mcp']['executed_tools'] == ['courses','semester','no_class_days','announcements']
    assert '助教' not in result.answer


def test_calendar_considers_term_closures_and_exams(ask):
    day = ask('下週一有什麼課？')
    assert '網頁程式設計' in day.answer and '15:40' in day.answer and '電腦教室' in day.answer
    assert '統計學' not in day.answer
    assert '校慶' in ask('11/11有哪些課').answer
    assert '期中考資訊' in ask('11/4有哪些課').answer
    assert '學期' in ask('2027-02-15有課嗎').answer
    week = ask('下週課表')
    assert '資料結構' in week.answer and '統計學' in week.answer


@pytest.mark.parametrize('q', ['今天有哪些課順便更新進度','今天哪門課最重要','明天有課嗎還有作業嗎',
                               '今天有什麼課請幫我請假','11/15前有哪些課'])
def test_timetable_preserves_unsupported_conditions(q):
    assert asyncio.run(direct_course_lookup(q, [{'name':'資料結構'}], None, Settings().reference_time)) is None


def test_remote_answer_weekday_must_agree_with_date():
    from tronclass.answer_check import check_answer, evidence_facts
    facts = evidence_facts([])
    assert not check_answer('2026-10-31（星期六）沒有課。', facts)
    bad = check_answer('今天是 **2026-10-31（星期五）**。', facts)
    assert bad[0]['code'] == 'wrong_weekday' and '星期六' in bad[0]['detail']
