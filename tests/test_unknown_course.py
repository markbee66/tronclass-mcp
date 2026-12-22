"""Midterm failure: a due date invented for a course that does not exist ("Data Science").

Two literal checks: a course name the visible data does not have gets no date or score, and a deadline
that appears nowhere in this turn's data or the student's own words is not shown.
"""
import pytest

from scripted_model import Scripted, approve, ask, decisions, plan
from tronclass.evidence import assignment_mentions, unknown_course_names

ENTITIES = [{'type': 'course', 'title': name, 'entity_id': key, 'course_id': key}
            for key, name in (('C01', '資料結構'), ('C02', '統計學'), ('C03', '網頁程式設計'))]
ALL = plan([{'tool': 'assignments', 'course_id': None}])
WRONG = '資料科學作業的截止日期是 11 月 10 日。'
FIXED = '可見資料中找不到資料科學這門課，無法確認作業期限。'


@pytest.mark.parametrize('question,names', [
    ('資料科學作業什麼時候截止？', ['資料科學']),
    ('你好，請問資料科學這門課的作業三何時截止？', ['資料科學']),
    ('會計學的期末考成績是多少？', ['會計學']),
    ('有機化學報告什麼時候交？', ['有機化學']),
])
def test_a_course_name_the_data_does_not_have_is_found(question, names):
    assert unknown_course_names(question, ENTITIES) == names


@pytest.mark.parametrize('question', [
    '資料結構作業三什麼時候截止？', '統計作業什麼時候交？', '資結作業三截止時間？', '網頁程式作業要交什麼？',
    '這週作業有哪些？', '所有作業的截止時間？', '我還有哪些作業沒交？', '小組作業什麼時候截止？',
    '目前各科的最終成績公布了嗎？', '我想查成績', '最近的作業是什麼？', '下週有作業要交嗎？',
    '系統有保存統計作業120分鐘、已做30分鐘的紀錄嗎？', '哪些課的作業快到期？', '未繳作業有幾項？',
])
def test_known_courses_short_names_and_general_questions_are_left_alone(question):
    assert unknown_course_names(question, ENTITIES) == []


@pytest.mark.parametrize('question,mentions', [
    ('資料結構作業 11/20 截止嗎？', []), ('作業11月20日截止', []), ('作業十一月二十日截止', []),
    ('作業三 11/13 截止嗎？', ['作業三']), ('作業12何時交？', ['作業12']), ('作業十一何時交？', ['作業十一']),
])
def test_a_date_after_the_word_assignment_is_not_its_number(question, mentions):
    assert [text for _, text in assignment_mentions(question)] == mentions


@pytest.mark.review_agent
def test_an_invented_deadline_goes_back_once_and_the_fix_is_adopted():
    model = Scripted([ALL], [approve(), approve()], [WRONG, FIXED])
    result = ask(model, '資料科學作業什麼時候截止？')
    assert result.answer.startswith(FIXED) and '11 月 10 日' not in result.answer
    assert decisions(result, 'answerer') == [(1, 'revise'), (2, 'accepted')]


@pytest.mark.review_agent
@pytest.mark.parametrize('question,wrong', [
    ('資料科學作業什麼時候截止？', WRONG),
    # A real date from another course is still wrong for this one.
    ('資料科學作業什麼時候截止？', '資料科學作業的截止日期是 11/13 12:00。'),
    ('資料科學作業三什麼時候截止？', '資料科學作業三的截止日期是 11/13 12:00。'),
    # An English name cannot be told from a translation, but the invented date is caught.
    ('Data Science 作業什麼時候截止？', 'Data Science 作業的截止日期是 11 月 10 日。'),
])
def test_a_repeated_invention_is_blocked(question, wrong):
    result = ask(Scripted([ALL], [approve(), approve()], [wrong, wrong]), question)
    assert result.metadata['route'] == 'evidence_blocked'
    assert '已攔截' in result.answer and wrong not in result.answer.split('**不一致之處**')[0]


@pytest.mark.review_agent
def test_a_direct_reply_without_a_query_is_blocked_too():
    result = ask(Scripted([plan(reply=WRONG)] * 2, [approve()]), '資料科學作業什麼時候截止？')
    assert result.metadata['route'] == 'evidence_blocked' and '11 月 10 日' not in result.answer


@pytest.mark.review_agent
@pytest.mark.parametrize('question,answer', [
    ('資料科學作業什麼時候截止？', FIXED),
    ('資料結構作業三什麼時候截止？', '資料結構作業三截止時間為 11/13 中午 12:00。\n\n建議提前到 11/12 完成作業，別拖到期限。'),
    ('這週作業有哪些？', '這週（10/26 到 11/1）沒有查到截止的作業。'),
    ('我記得資料科學作業 11/20 截止，對嗎？', '你提到 11/20 截止，但可見資料中找不到資料科學，無法確認。'),
])
def test_correct_answers_are_not_blocked(question, answer):
    calls = plan([{'tool': 'assignments', 'course_id': None}, {'tool': 'announcements', 'course_id': None}])
    result = ask(Scripted([calls], [approve(), approve()], [answer]), question)
    assert result.answer.startswith(answer) and result.metadata['route'] != 'evidence_blocked'
