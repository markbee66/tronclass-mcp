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
