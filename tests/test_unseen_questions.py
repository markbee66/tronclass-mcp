"""Faults that the 25 unseen questions found: progress reports that were not saved, and planned days read as deadlines."""
import json

import pytest

from tronclass.answer_check import check_answer, evidence_facts
from tronclass.config import Settings
from tronclass.learning_actions import mutation_requested, parse_actions
from tronclass.llm import ModelError
from tronclass.mcp_bridge import call_mcp
from tronclass.write_request import parse_request

TASKS = [('P01', '整理小組報告資料'), ('P02', '製作小組報告投影片'), ('P03', '完成資料結構練習'),
         ('P04', '等待組員回傳訪談紀錄'), ('P05', '閱讀課程公告'), ('P06', '複習統計學筆記')]
NAMES = [title for _, title in TASKS]


@pytest.mark.parametrize('question', [
    '複習統計學筆記做了20分鐘，還剩10分鐘。', '整理小組報告資料做完了。', '複習統計學筆記已經完成', 'P06 完成了',
    '把整理小組報告資料的期限延後一天', '把 P03 標記為完成', 'P03做了半小時', '完成資料結構練習還剩40分鐘',
    '今天複習統計學筆記花了25分鐘', '整理小組報告資料弄好了', '剛剛做完整理小組報告資料', '我剛讀完閱讀課程公告',
    '將製作小組報告投影片的重要性調高到3', '等待組員回傳訪談紀錄已經收到了，改成待辦', '多加一個待辦：買報告封面，11/3 前',
    '整理小組報告資料的剩餘時間改成20分鐘', '我今天晚上七點到九點有空，幫我記下來',
])
def test_a_plain_report_or_order_asks_to_save(question):
    assert mutation_requested(question, NAMES)


@pytest.mark.parametrize('question', [
    '複習統計學筆記做了多久？', '複習統計學筆記做完了嗎', '複習統計學筆記做完了沒', '整理小組報告資料還剩多少時間',
    '組員說整理小組報告資料做完了', '公告說整理小組報告資料完成了', '「整理小組報告資料做完了」這句是誰說的',
    '如果複習統計學筆記做完了，接下來做什麼', '整理小組報告資料做完了之後要做哪一項', '先做整理小組報告資料好不好',
    '完成資料結構練習', '完成資料結構練習要多久', '完成資料結構練習的期限是什麼時候', '不要把 P03 標記為完成',
    '哪些待辦做完了', '作業三做完了要交到哪', '還剩幾天要交作業三', '整理小組報告資料明天做完',
    '複習統計學筆記應該做完了', '整理小組報告資料要做完才能做投影片', '將會把時間改成晚上嗎',
])
def test_a_question_or_someone_elses_words_do_not(question):
    assert not mutation_requested(question, NAMES)


def test_the_saved_actions_use_the_same_rule_as_the_plan():
    action = '{"actions":[{"tool":"update_task_progress"}]}'
    with pytest.raises(ModelError, match='沒有明確'):
        parse_actions(action, '複習統計學筆記做完了嗎', {}, names=NAMES)
    with pytest.raises(ModelError, match='欄位無效'):  # past the gate: now the arguments are checked
        parse_actions(action, '複習統計學筆記做完了', {}, names=NAMES)


def test_done_words_accepted_by_the_gate_are_also_read_as_done():
    tasks = [dict(task_id=key, title=title) for key, title in TASKS]
    for words in ('做完了', '寫完了', '讀完了', '已經完成', '完成了', '弄好了', '弄完了', '搞定了'):
        assert 'done' in parse_request(f'整理小組報告資料{words}', tasks).for_task('P01').statuses, words


@pytest.fixture(scope='module')
def facts():
    settings = Settings()
    courses = call_mcp(settings, 'courses', {'course_id': None})[0]['records']
    return evidence_facts([{'tool': tool, **call_mcp(settings, tool, {'course_id': None})[0]}
                           for tool in ('assignments', 'announcements', 'course_work', 'no_class_days', 'quizzes')], courses)


def codes(answer, facts):
    return [finding['code'] for finding in check_answer(answer, facts)]


@pytest.mark.parametrize('answer', [
    '建議把資料結構作業三排在 **11/10（二）、11/11（三）、11/12（四）**，這樣 11/13 中午截止前還有緩衝。',
    '資料結構作業三可以在 11/9、11/10 和 11/12 各做一部分。',
    '資料結構作業三的截止是 11/13 12:00。\n- 11/11（三）校慶停課，當天沒有課，但作業截止不受影響。',
])
def test_days_in_a_list_and_days_off_are_not_deadlines(answer, facts):
    assert codes(answer, facts) == []


@pytest.mark.parametrize('answer,code', [
    ('資料結構作業三的截止是 11/10、11/11。', 'unsupported_deadline'),
    ('建議把資料結構作業三排在 11/12（四）、11/14（六）和 11/15（日）。', 'late_advice'),
    ('資料結構作業三要在 11/20 停課前交。', 'unsupported_deadline'),
])
def test_wrong_dates_in_the_same_shapes_are_still_found(answer, code, facts):
    assert code in codes(answer, facts)


def test_expected_answers_were_written_for_every_unseen_question():
    from pathlib import Path
    folder = Path(__file__).resolve().parents[1] / 'evaluation'
    cases = json.loads((folder / 'cases.unseen.json').read_text(encoding='utf-8'))
    earlier = {case['question'] for name in ('acceptance', 'round2')
               for case in json.loads((folder / f'cases.{name}.json').read_text(encoding='utf-8'))}
    assert len(cases) == 25 and all(case['expected'] and case['rubric'] for case in cases)
    assert not earlier & {case['question'] for case in cases}
