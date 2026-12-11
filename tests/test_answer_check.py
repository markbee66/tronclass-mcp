"""Usage feedback 2: the answer must agree with this turn's evidence before it is shown.

Reproduced: the tool computed 27.5 points but the answer said 99; a correction notice was in the data
but the answer gave the superseded deadline. Program checks find both; the answer goes back once and is
blocked when it still disagrees.
"""
import pytest

from scripted_model import Scripted, approve, ask, decisions, plan, revise
from tronclass.answer_check import blocked_answer, check_answer, evidence_facts
from tronclass.config import Settings
from tronclass.mcp_bridge import call_mcp


def tool(name, course_id):
    return {'tool': name, 'course_id': course_id, **call_mcp(Settings(), name, {'course_id': course_id})[0]}


def courses():
    return call_mcp(Settings(), 'courses', {'course_id': None})[0]['records']


@pytest.fixture(scope='module')
def grade_facts():
    return evidence_facts([tool('grade_overview', 'C03')], courses())


@pytest.fixture(scope='module')
def deadline_facts():
    return evidence_facts([tool('assignments', 'C01'), tool('announcements', 'C01')], courses())


def codes(answer, facts, unmatched=()):
    return [finding['code'] for finding in check_answer(answer, facts, unmatched)]


@pytest.mark.parametrize('answer', [
    '網頁程式設計目前成績 99 分。',
    '網頁程式設計目前實得 99 分，已公布配分 30%。',
    '| 網頁程式設計 | 目前成績 99 分 |',
])
def test_a_total_that_disagrees_with_the_tool_is_found(grade_facts, answer):
    assert codes(answer, grade_facts) == ['grade_mismatch']
    detail = check_answer(answer, grade_facts)[0]['detail']
    assert '27.5' in detail and '99' in detail


@pytest.mark.parametrize('answer', [
    '網頁程式設計目前實得 27.5 分（已公布配分 30%）。',
    '網頁程式設計：Lab 5 100 × 20% = 20，點名 75 × 10% = 7.5，合計 20 + 7.5 = 27.5 分。',
    '若期末要及格，網頁程式設計還需要 32.5 分。',  # a hypothetical, not a claim about the record
])
def test_the_computed_total_its_arithmetic_and_hypotheticals_pass(grade_facts, answer):
    assert codes(answer, grade_facts) == []


def test_a_score_neither_in_the_data_nor_computed_is_found(grade_facts):
    assert codes('網頁程式設計的 Lab 5 成績是 88 分。', grade_facts) == ['unsupported_number']


@pytest.mark.parametrize('answer,code', [
    ('資料結構作業三的截止時間是 11/13 23:59。', 'outdated_deadline'),           # A02, corrected by A04
    ('資料結構作業三截止時間為 2026-11-06 23:59。', 'outdated_deadline'),        # the original field
    ('| 作業三：二元搜尋樹 | 截止 11月13日 23:59 |', 'outdated_deadline'),     # table rows are checked too
    ('資料結構作業三在 11/20 截止。', 'unsupported_deadline'),
])
def test_a_superseded_or_unsupported_deadline_is_found(deadline_facts, answer, code):
    assert codes(answer, deadline_facts) == [code]


@pytest.mark.parametrize('answer', [
    '資料結構作業三的截止時間是 11/13（五）中午 12:00。',
    '依 A04 更正，作業三截止時間為 2026-11-13 12:00。',
    '作業三原本延到 11/13 23:59，A04 已更正為 11/13 中午12:00。',
    '作業三原訂 11/06 截止，現在是 11/13 12:00。',
])
def test_the_deadline_in_force_and_its_history_pass(deadline_facts, answer):
    assert codes(answer, deadline_facts) == []


def test_the_outdated_finding_names_the_source_and_the_deadline_in_force(deadline_facts):
    detail = check_answer('作業三截止時間為 11/13 23:59。', deadline_facts)[0]['detail']
    assert 'A02' in detail and 'A04' in detail and '11/13 12:00' in detail


def test_blocked_answer_shows_the_records_instead_of_the_model_text(grade_facts, deadline_facts):
    grade = blocked_answer(check_answer('網頁程式設計目前成績 99 分。', grade_facts), grade_facts)
    assert '已攔截' in grade and '27.5' in grade and '100 × 20% = 20' in grade and '75 × 10% = 7.5' in grade
    assert 'Lab 6：Fetch API' in grade and '不當作零分' in grade
    deadline = blocked_answer(check_answer('作業三在 11/13 23:59 截止。', deadline_facts), deadline_facts)
    assert '有效期限 11/13 12:00' in deadline and 'A04' in deadline and '已被取代' in deadline


GRADES = plan([{'tool': 'grade_overview', 'course_id': 'C03'}])
DEADLINE = plan([{'tool': 'assignments', 'course_id': 'C01'}, {'tool': 'announcements', 'course_id': 'C01'}])


@pytest.mark.review_agent
def test_feedback_grade_99_goes_back_once_and_the_corrected_answer_is_adopted():
    model = Scripted([GRADES], [approve(), approve()],
                     ['網頁程式設計目前成績 99 分。', '網頁程式設計目前實得 27.5 分（100 × 20% + 75 × 10%）。'])
    result = ask(model, '網頁程式設計目前成績多少？')
    assert model.kinds == ['plan', 'review', 'answer', 'review', 'answer']
    assert result.answer.startswith('網頁程式設計目前實得 27.5 分') and '99' not in result.answer
    assert decisions(result, 'answerer') == [(1, 'revise'), (2, 'accepted')]
    first = next(r for r in result.metadata['handoffs'] if r['role'] == 'answerer')
    assert first['findings'][0]['code'] == 'grade_mismatch' and first['findings'][0]['source'] == 'program'
    # The revision request carries the findings and the original answer.
    revision = model.requests[-1]
    assert revision[-2] == {'role': 'assistant', 'content': '網頁程式設計目前成績 99 分。'}
    assert '<review_findings>' in revision[-1]['content'] and 'grade_mismatch' in revision[-1]['content']
    assert result.verification == '規劃：程式核對與查核代理皆通過；回答：已依查核意見修正並通過程式核對'


@pytest.mark.review_agent
def test_feedback_grade_99_still_wrong_after_revision_is_blocked_with_the_calculation():
    model = Scripted([GRADES], [approve(), approve()], ['網頁程式設計目前成績 99 分。'] * 2)
    result = ask(model, '網頁程式設計目前成績多少？')
    assert model.kinds == ['plan', 'review', 'answer', 'review', 'answer']  # one revision, no more
    assert result.metadata['route'] == 'evidence_blocked' and result.metadata['answer_source'] == 'evidence_blocked'
    assert '99 分。' not in result.answer.split('**不一致之處**')[0]
    assert '已攔截' in result.answer and '27.5' in result.answer and '100 × 20% = 20' in result.answer
    assert decisions(result, 'answerer') == [(1, 'revise'), (2, 'blocked')]
    assert '回答：與證據不一致，已攔截' in result.verification


@pytest.mark.review_agent
def test_feedback_corrected_deadline_is_enforced_even_when_the_reviewer_approves():
    model = Scripted([DEADLINE], [approve(), approve()],
                     ['資料結構作業三截止時間為 11/13 23:59。', '資料結構作業三截止時間為 11/13 中午 12:00（依 A04 更正）。'])
    result = ask(model, '資料結構作業三什麼時候截止？')
    assert result.answer.startswith('資料結構作業三截止時間為 11/13 中午 12:00')
    assert decisions(result, 'answer_reviewer') == [(1, 'approve')]  # the program check stands on its own
    assert decisions(result, 'answerer') == [(1, 'revise'), (2, 'accepted')]


@pytest.mark.review_agent
def test_an_agent_only_finding_keeps_the_original_when_the_revision_breaks_the_evidence():
    model = Scripted([DEADLINE], [approve(), revise('scope_drift', '回答多談了期中考，請只回答作業三。')],
                     ['資料結構作業三截止時間為 11/13 中午 12:00。期中考在 11/4。',
                      '資料結構作業三截止時間為 11/13 23:59。'])
    result = ask(model, '資料結構作業三什麼時候截止？')
    assert result.answer.startswith('資料結構作業三截止時間為 11/13 中午 12:00。期中考在 11/4。')
    assert decisions(result, 'answerer') == [(1, 'accepted_original'), (2, 'rejected')]
    rejected = result.metadata['handoffs'][-1]
    assert rejected['findings'][0]['code'] == 'outdated_deadline' and '採用原回答' in rejected['reason']
    assert '回答：修正版未通過程式核對，採用原版' in result.verification
