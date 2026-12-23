"""When one assignment is due, answered by code. A date is stated only when the evidence settles it."""
import asyncio
import copy
import re

import pytest
from streamlit.testing.v1 import AppTest

from tronclass.config import ROOT, Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.database import CourseRepository
from tronclass.evidence import with_related_announcements

NOW = Settings().reference_time


class Forbidden:
    def complete(self, *args, **kwargs):
        raise AssertionError('No model call allowed')


def ask(question, **kwargs):
    settings = Settings(direct_course_queries=True)
    return create_backend(settings, client=Forbidden()).answer(
        AnswerRequest(question, settings.student_id, settings.reference_time, **kwargs))


@pytest.fixture(scope='module')
def data():
    settings = Settings()
    snapshot = CourseRepository(settings.db_path).snapshot(
        settings.student_id, sections=('courses', 'assignments', 'submissions', 'announcements'))
    return {key: snapshot[key] for key in ('courses', 'assignments', 'submissions', 'announcements')}


class Reader:
    """The course_work tool's shape over records a test may edit."""
    def __init__(self, data):
        self.data, self.calls = data, []

    async def call(self, name, arguments):
        assert name == 'course_work'
        self.calls.append(arguments)
        cid = arguments['course_id']
        states = {(s['course_id'], s['assignment_id']): s for s in self.data['submissions']}
        notices = self.data['announcements']
        return {'records': [dict(with_related_announcements(a, notices),
                                 submission_record=states.get((a['course_id'], a['assignment_id'])),
                                 announcements=[n for n in notices if n['course_id'] == a['course_id']])
                            for a in self.data['assignments'] if cid in (None, a['course_id'])]}


def lookup(question, data, now=NOW):
    from tronclass.direct_query import direct_course_lookup
    return asyncio.run(direct_course_lookup(question, data['courses'], Reader(data), now))


def notice(data, course_id, title, content, posted_at='2026-10-31 08:00'):
    changed = copy.deepcopy(data)
    changed['announcements'].append(dict(announcement_id='A99', course_id=course_id, posted_at=posted_at,
                                         author='老師', title=title, content=content))
    return changed


# ---------------------------------------------------------------- the example in the input box

@pytest.mark.parametrize('language', ['zh', 'en'])
def test_the_example_in_the_input_box_needs_no_model(language, monkeypatch):
    monkeypatch.delenv('OLLAMA_MODEL', raising=False)
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=20)
    app.session_state['ui_language'] = language
    app.run()
    hint = app.chat_input[0].placeholder
    assert hint.startswith({'zh': '不接模型也能問', 'en': 'No model? Ask in Chinese'}[language])
    result = ask(re.search('資料結構.+？', hint)[0])
    assert result.metadata['model_calls'] == 0 and result.metadata['mcp_called']
    assert '12:00' in result.answer and 'A04' in result.answer
    assert result.metadata['mcp']['executed_tools'] == ['courses', 'course_work']


def test_the_correction_wins_and_older_times_are_marked_as_replaced():
    answer = ask('資料結構作業三什麼時候截止？').answer
    first, rest = answer.split('\n', 1)
    assert '2026-11-13（五）12:00' in first and '23:59' not in first
    assert '不是晚上 23:59' in rest                                # the notice itself, word for word
    old = next(line for line in rest.splitlines() if '不再適用' in line)
    assert '2026-11-06 23:59' in old and '11/13 23:59' in old and 'A02' in old
    assert '未繳' in rest and '13 天 3 小時' in rest


@pytest.mark.parametrize('question', [
    '資料結構作業三何時截止', '請問資料結構的作業三什麼時候要交？', '資料結構作業3的截止時間', '資料結構第三次作業幾號截止',
    '早安，資料結構作業三什麼時候截止呢？', '我的資料結構作業三的截止日期是什麼時候？', '資料結構 作業三：二元搜尋樹 什麼時候到期',
    '資料結構作業三最晚什麼時候交', '資料結構作業三的期限是哪一天', '資料結構二元搜尋樹作業幾點截止', '幫我查資料結構作業三的截止時間',
    '資料結構作業三什麼時候截止？請附上依據。', '資料結構作業三的截止時間，請列出來源',
    '資料結構 HW3 的 deadline 是什麼時候？'])
def test_wordings_of_the_same_question(question):
    result = ask(question)
    assert '12:00' in result.answer.split('\n', 1)[0]
    assert {s['id'] for s in result.sources} == {'C01-HW3', 'A04'}
    assert result.focus['candidates'][0]['course_id'] == 'C01'


@pytest.mark.parametrize('question,expected', [
    ('統計學作業三什麼時候截止？', ['2026-11-05（四）13:40', '紙本繳交', 'A06']),
    ('統計作業三什麼時候截止？', ['2026-11-05（四）13:40']),
    ('網頁 Lab 6 什麼時候截止？', ['2026-11-02（一）23:59', 'A07']),
    ('Lab6 幾號要交？', ['2026-11-02（一）23:59']),
    ('通識的心得報告二什麼時候截止？', ['2026-10-30（五）23:59', '已逾期', 'A09']),
    ('通識報告三什麼時候交', ['2026-12-08（二）23:59']),
    ('統計學期中報告定稿什麼時候截止', ['2026-11-26（四）23:59']),
    ('資料結構作業一什麼時候截止', ['2026-09-30（三）23:59', '已繳'])])
def test_each_kind_of_assignment(question, expected):
    answer = ask(question).answer
    assert all(text in answer for text in expected), answer
    assert '還有' not in answer or '已逾期' not in answer


def test_no_stored_deadline_is_said_plainly_with_the_note():
    answer = ask('資料結構作業四什麼時候截止？').answer
    assert '沒有登錄確切的截止時間' in answer and '第 12 週上課前繳交' in answer and '2026-1' not in answer.split('\n', 1)[0]


def test_a_name_shared_by_two_courses_lists_both():
    result = ask('作業三什麼時候截止？')
    assert '資料結構' in result.answer and '2026-11-13（五）12:00' in result.answer
    assert '統計學' in result.answer and '2026-11-05（四）13:40' in result.answer
    assert {s['id'] for s in result.sources} == {'C01-HW3', 'A04', 'C02-HW3', 'A06'}


def test_a_shared_name_or_a_whole_course_lists_every_match():
    both = ask('統計學期中報告什麼時候截止？').answer
    assert '初稿' in both and '2026-11-12（四）23:59' in both and '定稿' in both and '2026-11-26（四）23:59' in both
    course = ask('資料結構的作業什麼時候截止？').answer
    assert all(name in course for name in ('作業一', '作業二', '作業三', '作業四'))
    assert course.index('作業三：') < course.index('作業四：') < course.index('作業一：')    # still to hand in, first


# ---------------------------------------------------------------- questions left to the model

@pytest.mark.parametrize('question', [
    '資料結構作業五什麼時候截止？', '微積分作業三什麼時候截止？', '資料結構期中考什麼時候截止', '作業什麼時候截止',
    '資料結構作業三什麼時候公布', '資料結構作業三什麼時候交的', '資料結構作業三什麼時候開始', '資料結構作業三什麼時候成績出來',
    '資料結構作業三什麼時候截止？遲交會怎樣？', '資料結構作業三跟作業四什麼時候截止', '資料結構作業三沒有延期嗎',
    '把資料結構作業三的截止時間改成 11/20', '資料結構作業三的截止時間延後一天', '聽說資料結構作業三 11/20 截止',
    '資料結構作業三什麼時候截止，順便新增待辦', '假設檢定什麼時候截止', '資料結構作業三：假設檢定什麼時候截止',
    '網頁的期末專題什麼時候交', '通識期末報告什麼時候截止', '那作業三呢？',
    # The course data is in Chinese; the model reads English.
    'When is Data Structures assignment 3 due?', 'When is lab 6 due?', 'Homework 3 deadline?', 'Lab 6 deadline'])
def test_anything_else_is_left_to_the_model(question, data):
    assert lookup(question, data) is None


@pytest.mark.parametrize('course_id,title,content', [
    ('C01', '作業三再延期', '作業三延期，新的時間另行公告。'),
    ('C01', '作業三截止時間調整', '作業三截止時間提前，請留意課堂說明。'),
    ('C01', '颱風停課', '因颱風停課，所有作業一律延後三天。'),
    ('C01', '二元搜尋樹延期', '二元搜尋樹延後到期中考後再收。'),
    ('C01', '作業三時間', '作業三截止時間由 11/13 改為 11/20 23:59。')])
def test_an_unsettled_change_is_never_answered_from_the_old_date(course_id, title, content, data):
    assert lookup('資料結構作業三什麼時候截止？', notice(data, course_id, title, content)) is None


def test_changes_elsewhere_do_not_block_the_answer(data):
    for args in (('C02', '颱風停課', '所有作業一律延後三天。'), ('C01', '作業四延期', '作業四延期，時間另行公告。'),
                 ('C01', '小考延期', '二元搜尋樹的小考延後一週。')):
        assert '12:00' in lookup('資料結構作業三什麼時候截止？', notice(data, *args))['answer'].split('\n', 1)[0]


def test_a_newer_notice_with_one_date_is_followed(data):
    later = notice(data, 'C01', '作業三再延期', '作業三截止時間延到 11/20（五）18:00。')
    result = lookup('資料結構作業三什麼時候截止？', later)
    assert '2026-11-20（五）18:00' in result['answer'].split('\n', 1)[0] and 'A99' in result['answer']
    day_only = notice(data, 'C01', '作業三再延期', '作業三延到 11/20 截止。')
    first = lookup('資料結構作業三什麼時候截止？', day_only)['answer'].split('\n', 1)[0]
    assert '11/20' in first and '沒有註明幾點' in first and '23:59' not in first and '00:00' not in first


def test_status_follows_the_time_and_the_submission_record(data):
    late = lookup('資料結構作業三什麼時候截止？', data, now='2026-11-14T09:00:00+08:00')['answer']
    assert '已逾期' in late and '還有' not in late
    unknown = copy.deepcopy(data)
    unknown['submissions'] = [s for s in unknown['submissions'] if s['assignment_id'] != 'C01-HW3']
    assert '繳交狀態不明' in lookup('資料結構作業三什麼時候截止？', unknown)['answer']


def test_only_the_named_course_is_read(data):
    from tronclass.assignment_deadline import deadline_lookup
    reader = Reader(data)
    asyncio.run(deadline_lookup('資料結構作業三什麼時候截止？', data['courses'], reader, NOW))
    asyncio.run(deadline_lookup('Lab 6 什麼時候截止？', data['courses'], reader, NOW))
    assert reader.calls == [{'course_id': 'C01'}, {'course_id': None}]
    asyncio.run(deadline_lookup('今天有什麼課', data['courses'], reader, NOW))
    assert len(reader.calls) == 2
