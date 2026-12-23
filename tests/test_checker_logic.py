"""The answer checker as a whole, on generated data instead of the evaluation questions."""
import pytest

from evaluation.checker_audit import run
from scripted_model import Scripted, approve, ask, plan
from test_live_run_fixes import facts  # noqa: F401  (fixture: the example student's records)
from tronclass.answer_check import check_answer, statements, without_sentences
from tronclass.evidence import assignment_mentions, unknown_course_names


# A score without its course can belong to a same-named item of another course: hence 1%.
@pytest.mark.parametrize('wording,most_blocked,most_passed', [('development', 0, 0), ('held-out', 0, .01)])
def test_error_rates_on_generated_courses(wording, most_blocked, most_passed):
    totals, errors, examples = run(wording, 40, seed=5000)
    for truth, most in ((True, most_blocked), (False, most_passed)):
        count = sum(n for key, n in totals.items() if key[0] == truth)
        wrong = {key[1]: n for key, n in errors.items() if key[0] == truth}
        assert sum(wrong.values()) <= most * count, (wrong, [examples[key] for key in errors if key[0] == truth])


def codes(answer, facts):  # noqa: F811
    return [finding['code'] for finding in check_answer(answer, facts)]


@pytest.mark.parametrize('answer,expected', [
    ('| 作業 | 截止 |\n|---|---|\n| 資料結構 作業三：二元搜尋樹 | 11/13 12:00 |', []),
    ('| 作業 | 截止 |\n|---|---|\n| 資料結構 作業三：二元搜尋樹 | 11/15 12:00 |', ['unsupported_deadline']),
    ('| 截止 | 作業 |\n|:-:|:-:|\n| 11/13 23:59 | 資料結構 作業三：二元搜尋樹 |', ['outdated_deadline']),
    ('資料結構作業三建議在 11/8 前先寫完並測試。', []),
    ('資料結構作業三建議在 11/20 前寫完並上傳。', ['late_advice']),
    ('資料結構作業七在 11/13 12:00 截止。', ['claim_about_missing']),
])
def test_a_date_is_compared_with_what_it_is_said_to_be(facts, answer, expected):  # noqa: F811
    assert codes(answer, facts) == expected


def test_a_table_row_keeps_its_source_text():
    table = '| 項目 | 期限 |\n|---|---|\n| 作業三 | 11/13 |'
    assert list(statements(table))[-1] == (0, '作業三，期限：11/13', '| 作業三 | 11/13 |')


# ---------------------------------------------------------------- a wording problem costs one sentence, a wrong fact the answer

def test_only_the_faulty_wording_is_removed():
    answer = 'P05 已經完成。\n\n這門課沒有任何公告。\n\n其他待辦還沒完成。'
    finding = dict(code='unqueried_source', detail='本輪未查詢公告。', raw=['這門課沒有任何公告。'])
    shown = without_sentences(answer, [finding])
    assert '沒有任何公告' not in shown and shown.startswith('P05 已經完成。\n\n其他待辦還沒完成。') and '已移除' in shown
    assert without_sentences(answer, [finding, dict(code='outdated_deadline', detail='')]) is None
    assert without_sentences('這門課沒有任何公告。', [finding]) is None


@pytest.mark.review_agent
def test_a_repeated_wording_problem_does_not_withhold_the_answer():
    answer = 'P06 目前是待辦，剩餘 30 分鐘。\n\n另外，統計學沒有相關公告。'
    model = Scripted([plan([{'tool': 'personal_tasks', 'course_id': None}])], [approve(), approve()], [answer, answer])
    result = ask(model, 'P06 剩多少時間，順便說明？')
    assert result.metadata['route'] == 'tools' and '剩餘 30 分鐘' in result.answer and '沒有相關公告' not in result.answer
    assert '已移除與證據不符的句子' in result.verification


@pytest.mark.review_agent
def test_a_repeated_wrong_deadline_still_withholds_the_answer():
    answer = '資料結構作業三在 11/13 23:59 截止。\n\n其他作業請見清單。'
    calls = [{'tool': name, 'course_id': 'C01'} for name in ('assignments', 'announcements')]
    result = ask(Scripted([plan(calls)], [approve(), approve()], [answer, answer]), '資料結構作業三的期限，順便說明？')
    assert result.metadata['route'] == 'evidence_blocked'


@pytest.mark.review_agent
def test_a_made_up_focus_does_not_cost_an_answer_from_records():
    focus = {'candidates': [{'type': 'assignment', 'course_id': 'C02', 'entity_id': 'C02-HW99'}], 'confirmed': True}
    model = Scripted([plan([{'tool': 'personal_tasks', 'course_id': None}], focus_action='replace', focus=focus)],
                     [approve(), approve()], ['P06 還剩 30 分鐘。'])
    result = ask(model, 'P06 剩多少時間，順便說明？')
    assert result.answer.startswith('P06 還剩 30 分鐘。') and result.focus == {'candidates': [], 'confirmed': False}


# ---------------------------------------------------------------- reading the question

@pytest.mark.parametrize('question,expected', [
    ('作業三一共幾頁', ['作業三']), ('作業二跟作業三一樣嗎', ['作業二', '作業三']), ('作業十二在哪裡交', ['作業十二']),
    ('作業一共有幾項', []), ('作業五點前要交嗎', []), ('作業三項都要交嗎', []), ('作業三項目有哪些', ['作業三']),
    ('作業三週五交嗎', ['作業三']), ('作業十一月底要交嗎', []), ('作業 12:00 截止嗎', []), ('期中考週要不要交作業', []),
])
def test_only_a_number_that_names_the_assignment_is_read_as_one(question, expected):
    assert [text for _, text in assignment_mentions(question)] == expected


@pytest.mark.parametrize('question,expected', [
    ('日文課的期末考範圍', ['日文']), ('微積分作業什麼時候交', ['微積分']), ('必修課的作業', []), ('兩門課的成績', []),
    ('老師出的作業', []), ('線上考試在哪', []),
])
def test_general_words_are_not_course_names(question, expected):
    entities = [dict(type='course', course_id='C01', entity_id='C01', title='資料結構')]
    assert unknown_course_names(question, entities) == expected
