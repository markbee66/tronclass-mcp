"""Defects found by the live accuracy run of 23 December 2026 (docs/live-evaluation-2026-12-23.md).

The checker blocked right answers that quoted an old deadline, today's date or a to-do's own deadline;
a question about one task was treated as a request for an earlier plan; "作業120分鐘" was read as an
assignment number; a made-up focus ended the turn with an error. The wordings here differ from the
evaluation questions, and each relaxed check keeps wrong answers that must still be found.
"""
import pytest

from scripted_model import Scripted, approve, ask, plan
from tronclass.answer_check import check_answer, evidence_facts
from tronclass.config import Settings
from tronclass.evidence import assignment_mentions
from tronclass.mcp_bridge import call_mcp


def tool(name, course_id=None):
    return {'tool': name, 'course_id': course_id, **call_mcp(Settings(), name, {'course_id': course_id})[0]}


@pytest.fixture(scope='module')
def facts(tmp_path_factory):
    # Read once, from a new planner database and never the student's own.
    import tronclass.mcp_bridge
    from tronclass.mcp_server import create_server
    with pytest.MonkeyPatch.context() as patch:
        patch.setattr(tronclass.mcp_bridge, 'server_target', create_server)
        patch.setenv('TRONCLASS_PLANNER_DB_PATH', str(tmp_path_factory.mktemp('facts') / 'planner.db'))
        courses = call_mcp(Settings(), 'courses', {'course_id': None})[0]['records']
        return evidence_facts([tool('assignments'), tool('announcements'), tool('personal_tasks')], courses)


def codes(answer, facts):
    return [finding['code'] for finding in check_answer(answer, facts)]


IN_FORCE = '作業三：二元搜尋樹的有效期限是 11/13 中午 12:00（依 A04 更正）。'


# ---------------------------------------------------------------- quoting an old deadline

@pytest.mark.parametrize('history', [
    '- A02「作業三延期」把作業三延到 11/13 23:59。',
    '- 10/28 的公告「作業三延期」曾將截止時間延到 11/13 23:59。',
    '| 作業三 | A02 | 10/28 09:15 | 截止延到 11/13（五）23:59 |',
    '| 作業三原始期限（系統欄位） | 2026-11-06 23:59 |',
    '作業三截止 11/13 23:59（已被後續公告更正）。',
])
@pytest.mark.parametrize('order', ['before', 'after'])
def test_an_old_deadline_named_as_such_passes_beside_the_one_in_force(facts, history, order):
    lines = [history, IN_FORCE] if order == 'before' else [IN_FORCE, history]
    assert codes('\n\n'.join(lines), facts) == []


@pytest.mark.parametrize('answer', [
    'A02「作業三延期」把作業三延到 11/13 23:59。',                                  # the one in force is missing
    '作業三截止時間為 11/13 23:59（依 A02）。\n\nA04 另外提到 11/13 12:00。',      # the old one is the answer
    '依 A02「作業三延期」，作業三截止時間為 11/13 23:59。\n\n' + IN_FORCE,
    'A02「作業三延期」有效，作業三以 11/13 23:59 為準。\n\n' + IN_FORCE,
    '作業三的截止時間是 11/13 23:59。\n\n' + IN_FORCE,                               # not attributed to the old notice
    '作業三截止時間為 11/13 23:59（已更正）。',                                       # claims to be the corrected one
])
def test_an_old_deadline_given_as_the_answer_is_still_found(facts, answer):
    assert 'outdated_deadline' in codes(answer, facts)


# ---------------------------------------------------------------- dates that are not deadlines

@pytest.mark.parametrize('answer', [
    IN_FORCE + '\n今天為 2026/10/31（週六），距離截止還有 13 天。',
    IN_FORCE + '今天是 10/31，記得在截止前上傳。',
])
def test_todays_date_is_not_a_deadline(facts, answer):
    assert codes(answer, facts) == []


@pytest.mark.parametrize('answer', [
    '作業三今天 10/31 截止。',
    '作業三的期限今天是 10/31 截止。',
    '作業三明天 11/1 截止。',
])
def test_a_deadline_said_to_be_today_or_tomorrow_is_still_found(facts, answer):
    assert codes(answer, facts) == ['unsupported_deadline']


# ---------------------------------------------------------------- a to-do's own deadline

@pytest.mark.parametrize('answer', [
    '統計學作業三須在 11/5 13:40 交到講台。\n- 「複習統計學筆記」是個人待辦，截止 11/3 20:00。',
    '統計學作業三和 P06 不同：作業三 11/5 13:40 截止，P06 截止 11/3（二）20:00。',
])
def test_a_tasks_own_deadline_is_not_taken_for_the_assignment_named_before_it(facts, answer):
    assert codes(answer, facts) == []


@pytest.mark.parametrize('answer', [
    '統計學作業三和 P06 不同：P06 是待辦，作業三 11/3 20:00 截止。',       # the task's date given to the assignment
    '統計學作業三須在 11/5 13:40 交。「複習統計學筆記」截止 11/9 20:00。',   # not the task's date either
])
def test_a_wrong_date_beside_a_task_is_still_found(facts, answer):
    assert 'unsupported_deadline' in codes(answer, facts)


# ---------------------------------------------------------------- assignment numbers

@pytest.mark.parametrize('question,mentions', [
    ('我記錄了統計作業90分鐘嗎？', []), ('作業 45 分鐘做得完嗎？', []), ('作業三十分鐘夠嗎？', []),
    ('這份作業2小時夠嗎？', []), ('作業佔成績多少，作業20%嗎？', []),
    ('作業3分數是多少？', ['作業3']), ('作業三分數是多少？', ['作業三']), ('作業三 90 分鐘做得完嗎？', ['作業三']),
])
def test_an_amount_after_the_word_assignment_is_not_its_number(question, mentions):
    assert [text for _, text in assignment_mentions(question)] == mentions


# ---------------------------------------------------------------- whole turns

TASKS = {'tool': 'personal_tasks', 'course_id': None}


@pytest.mark.review_agent
@pytest.mark.parametrize('question', ['P03 有排進今天嗎？', '你把整理小組報告資料排進去，就算完成了嗎？'])
def test_a_question_about_one_task_reads_its_record_when_no_plan_was_saved(question):
    model = Scripted([plan(recall_plan_ref=0)], [approve(), approve()], ['這項待辦目前還沒有完成。'])
    result = ask(model, question)
    assert result.metadata['recall'] is None and result.metadata['route'] == 'tools'
    assert [row['tool'] for row in result.metadata['tool_results']] == ['personal_tasks']
    assert result.answer.startswith('這項待辦目前還沒有完成。')


@pytest.mark.review_agent
@pytest.mark.parametrize('question', ['你剛剛排的計畫裡有 P03 嗎？', '上次的排程再給我看一次'])
def test_a_request_for_an_earlier_plan_still_says_there_is_none(question):
    model = Scripted([plan(recall_plan_ref=0)], [approve()])
    result = ask(model, question)
    assert result.metadata['route'] == 'recall' and '沒有先前的排程紀錄' in result.answer


@pytest.mark.review_agent
def test_a_made_up_focus_for_a_missing_item_does_not_end_the_turn():
    made_up = {'candidates': [{'type': 'assignment', 'course_id': 'C03', 'entity_id': 'C03-LAB12'}], 'confirmed': True}
    model = Scripted([plan([{'tool': 'assignments', 'course_id': 'C03'}], focus_action='replace', focus=made_up)])
    result = ask(model, '網頁程式設計 Lab 12 何時截止？')
    assert result.metadata['route'] == 'insufficient_evidence' and 'Lab 12' in result.answer
    assert result.focus == {'candidates': [], 'confirmed': False}


@pytest.mark.review_agent
def test_a_date_the_student_did_not_give_does_not_narrow_the_workload():
    calls = [TASKS, {'tool': 'workload_overview', 'course_id': None, 'date': '2026-10-31'}]
    model = Scripted([plan(calls)], [approve(), approve()], ['連同前置任務共 105 分鐘。'])
    result = ask(model, '為什麼做投影片要算 105 分鐘？')
    overview = next(row for row in result.metadata['tool_results'] if row['tool'] == 'workload_overview')
    assert 'P02' in {task['task_id'] for task in overview['tasks']}


@pytest.mark.review_agent
def test_a_date_the_student_gave_still_limits_the_workload():
    calls = [TASKS, {'tool': 'workload_overview', 'course_id': None, 'date': '2026-10-31'}]
    model = Scripted([plan(calls)], [approve(), approve()], ['今天到期的有兩項。'])
    result = ask(model, '10/31 結束前的工作為什麼算 75 分鐘？')
    overview = next(row for row in result.metadata['tool_results'] if row['tool'] == 'workload_overview')
    assert 'P02' not in {task['task_id'] for task in overview['tasks']}


# The second live run answered "有" (yes, it is scheduled) for a task that was only due that day.
CLAIM = '有，P05 今天的截止時間是 18:00，狀態是已完成。'
HONEST = '這個聊天室沒有排程紀錄，無法說 P05 有沒有排入。P05 目前已完成，不會再安排。'


@pytest.mark.review_agent
def test_a_task_is_not_called_scheduled_when_no_plan_was_saved():
    model = Scripted([plan(recall_plan_ref=0)], [approve()], [CLAIM, HONEST])
    result = ask(model, 'P05 有排進今天嗎？')
    assert result.answer.startswith(HONEST)
    assert '沒有已保存的排程' in model.requests[model.kinds.index('answer')][0]['content']


@pytest.mark.review_agent
def test_a_repeated_claim_of_a_schedule_is_blocked():
    model = Scripted([plan(recall_plan_ref=0)], [approve()], [CLAIM, 'P05 已排入今天的計畫。'])
    result = ask(model, 'P05 有排進今天嗎？')
    assert result.metadata['route'] == 'evidence_blocked' and '沒有已保存的排程' in result.answer


@pytest.mark.parametrize('answer,found', [
    ('有，今天 18:00 截止。', True), ('是的，P05 今天有排。', True), ('P05 已經排進今天了。', True),
    ('P05 今天有排入。', True), ('**有**，P05 在今天。', True),
    ('沒有排入，P05 已完成。', False), ('P05 沒有被排進今天的計畫。', False), ('不是。排進去不代表完成。', False),
    ('無法確認 P05 是否已排入。', False), ('目前沒有紀錄顯示 P05 已排入。', False), ('有一項待辦 P05，已完成。', False),
])
def test_what_counts_as_a_claim_of_a_schedule(answer, found):
    from tronclass.answer_check import schedule_claims
    assert bool(schedule_claims(answer)) == found


# ---------------------------------------------------------------- a to-do whose name contains 公告

def with_tasks(*titles):
    """Evidence of a turn that read the to-dos and no announcements."""
    records = [dict(task_id=f'P{90 + n}', title=title, deadline=None, status='pending') for n, title in enumerate(titles)]
    return evidence_facts([dict(tool='personal_tasks', course_id=None, records=records)], [])


@pytest.mark.parametrize('answer', [
    '這個聊天室沒有替「整理社團公告」建立排程。',
    '沒有把整理社團公告排進今天。',
    '目前找不到 P90 整理社團公告的投入紀錄。',
    '整理社團公告沒有排入計畫。',
    '| P90 | 整理社團公告 | 無 |',
    '沒有安排「課程公告」（P91）這項待辦。',
])
def test_a_task_name_with_the_word_announcement_is_not_a_claim_about_announcements(answer):
    assert codes(answer, with_tasks('整理社團公告', '課程公告')) == []


@pytest.mark.parametrize('answer', [
    '沒有相關公告。', '公告：無', '目前查無課程公告。',
    '沒有與「整理社團公告」有關的公告。',                # the name is there, and so is the claim
    '「整理社團公告」還沒完成，而且這門課沒有公告。',
    '這門課沒有課程公告。',                              # a to-do has this name, but the words claim more
])
def test_a_claim_that_there_are_no_announcements_is_still_found(answer):
    assert codes(answer, with_tasks('整理社團公告', '課程公告')) == ['unqueried_source']


@pytest.mark.review_agent
def test_a_right_answer_about_a_task_named_after_announcements_is_shown():
    answer = '沒有。這個聊天室沒有已保存的排程，也沒有為「閱讀課程公告」（P05）建立排程；它已經完成。'
    result = ask(Scripted([plan(recall_plan_ref=0)], [approve(), approve()], [answer]), 'P05 有排進今天嗎？')
    assert result.metadata['route'] == 'tools' and result.answer.startswith(answer)
