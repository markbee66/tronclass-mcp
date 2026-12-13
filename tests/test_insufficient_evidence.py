"""Usage feedback 3: when the named item is not in the data, say so; never give it a date first.

Reproduced: the answer said "作業五 11/20 截止" and then said 作業五 could not be found.
"""
import pytest

from scripted_model import Scripted, approve, ask, decisions, plan
from tronclass.assistant import UNSUPPORTED_REPLY
from tronclass.review import UNAVAILABLE_NOTE

pytestmark = pytest.mark.review_agent

ASSIGNMENTS = [{'tool': 'assignments', 'course_id': 'C01'}]


def test_feedback_missing_assignment_gets_no_date_and_no_answer_model():
    model = Scripted([plan(ASSIGNMENTS)])
    result = ask(model, '資料結構作業五什麼時候截止？')
    assert model.kinds == ['plan']  # decided by the program: no reviewer, no query, no answer model
    assert result.metadata['route'] == 'insufficient_evidence'
    assert '11/20' not in result.answer and '找不到「資料結構 作業五」' in result.answer
    assert '作業一：陣列與鏈結串列' in result.answer and '作業四：雜湊表' in result.answer
    assert result.verification == '規劃：由程式依問題直接處理，未交查核代理'


def test_feedback_a_direct_reply_dating_the_missing_assignment_is_replaced():
    model = Scripted([plan(reply='作業五在 11/20 截止。')])
    result = ask(model, '資料結構作業五什麼時候截止？')
    assert model.kinds == ['plan']
    assert '11/20' not in result.answer and '找不到「資料結構 作業五」' in result.answer


def test_dating_the_missing_item_beside_a_real_one_goes_back_and_the_fix_is_adopted():
    question = '資料結構作業三和作業五什麼時候截止？'
    calls = [*ASSIGNMENTS, {'tool': 'announcements', 'course_id': 'C01'}]
    fixed = '資料結構作業三截止時間為 11/13 中午 12:00（A04）。作業五在可見資料中找不到，無法確認。'
    model = Scripted([plan(calls)], [approve(), approve()],
                     ['資料結構作業三截止時間為 11/13 中午 12:00。作業五在 11/20 截止。', fixed])
    result = ask(model, question)
    assert model.kinds == ['plan', 'review', 'answer', 'review', 'answer']
    assert result.answer.startswith(fixed) and '11/20' not in result.answer
    first = next(r for r in result.metadata['handoffs'] if r['role'] == 'answerer')
    assert [item['code'] for item in first['findings']] == ['claim_about_missing']
    assert decisions(result, 'answerer') == [(1, 'revise'), (2, 'accepted')]


def test_dating_the_missing_item_again_after_revision_is_blocked():
    calls = [*ASSIGNMENTS, {'tool': 'announcements', 'course_id': 'C01'}]
    wrong = '資料結構作業三截止時間為 11/13 中午 12:00。作業五在 11/20 截止。'
    model = Scripted([plan(calls)], [approve(), approve()], [wrong, wrong])
    result = ask(model, '資料結構作業三和作業五什麼時候截止？')
    assert result.metadata['route'] == 'evidence_blocked'
    assert '作業五在 11/20 截止。' not in result.answer.split('**不一致之處**')[0]
    assert '已攔截' in result.answer


def test_a_direct_reply_with_an_unqueried_course_deadline_must_query_instead():
    fixed = plan([*ASSIGNMENTS, {'tool': 'announcements', 'course_id': 'C01'}])
    model = Scripted([plan(reply='資料結構作業三在 11/13 23:59 截止。'), fixed], [approve(), approve()],
                     ['資料結構作業三截止時間為 11/13 中午 12:00。'])
    result = ask(model, '資料結構作業三什麼時候截止？')
    assert model.kinds == ['plan', 'review', 'plan', 'answer', 'review']
    assert decisions(result, 'planner') == [(1, 'revise'), (2, 'accepted')]
    first = next(r for r in result.metadata['handoffs'] if r['role'] == 'planner')
    assert [item['code'] for item in first['findings']] == ['unsupported_reply']
    assert result.answer.startswith('資料結構作業三截止時間為 11/13 中午 12:00。')


def test_a_direct_reply_that_still_states_course_facts_is_blocked():
    reply = plan(reply='資料結構作業三在 11/13 23:59 截止。')
    model = Scripted([reply, reply], [approve()])
    result = ask(model, '資料結構作業三什麼時候截止？')
    assert model.kinds == ['plan', 'review', 'plan']
    assert result.answer == UNSUPPORTED_REPLY and result.metadata['route'] == 'evidence_blocked'
    assert decisions(result, 'planner') == [(1, 'revise'), (2, 'blocked')]


def test_every_query_empty_is_stated_without_an_answer_model():
    model = Scripted([plan([{'tool': 'learning_goals', 'course_id': None}])], [approve()])
    result = ask(model, '我目前保存了什麼學習目標？')
    assert model.kinds == ['plan', 'review']
    assert result.metadata['route'] == 'insufficient_evidence'
    assert 'learning_goals' in result.answer and '0 筆' in result.answer and UNAVAILABLE_NOTE not in result.answer
