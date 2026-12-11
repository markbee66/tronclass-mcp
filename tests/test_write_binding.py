"""Feedback items 4 and 5: every requested field is handled, and each value is bound to its own task and field.

Each test reproduces one escape from the usage feedback with the model output fixed, so only the program decides.
"""
import pytest

from tronclass.config import Settings
from tronclass.learning_actions import (ClarificationNeeded, check_actions, mutation_requested, saved_update_receipt,
                                        verify_actions, verify_saved)
from tronclass.planning import PlannerRepository, planner_path
from tronclass.write_request import parse_request

NO_FOCUS = {'candidates': [], 'confirmed': False}


def state():
    return PlannerRepository(planner_path(), Settings().student_id).state()


def progress(task_id, completed=None, remaining=None, note=None):
    return {'tool': 'update_task_progress', 'arguments': dict(task_id=task_id, completed_minutes=completed,
                                                             remaining_minutes=remaining, progress_note=note)}


def edit(task_id, **changes):
    return {'tool': 'update_personal_task', 'arguments': {'task_id': task_id, 'changes': changes}}


def status(task_id, value):
    return {'tool': 'set_task_status', 'arguments': {'task_id': task_id, 'status': value}}


def codes(actions, question):
    return sorted(item['code'] for item in check_actions(actions, state(), NO_FOCUS, question))


def test_a_name_containing_finished_does_not_allow_zero():
    """Reported: asked for 30 minutes left, 0 was saved, because the task name contains 「完成」."""
    question = '請把完成資料結構練習改成剩30分鐘'
    assert codes([progress('P03', remaining=0)], question) == ['value_mismatch']
    assert codes([progress('P03', remaining=30)], question) == []
    # A stated remaining value wins over completion words; zero needs the student to say so.
    assert codes([progress('P03', remaining=0)], '我做完整理小組報告資料了，完成資料結構練習剩30分鐘') == ['value_mismatch']
    assert codes([progress('P01', remaining=0)], '我做完整理小組報告資料了') == []
    assert codes([progress('P03', remaining=0)], '完成資料結構練習已經不剩了，請更新') == []


def test_values_swapped_between_two_tasks_are_caught():
    """Reported: the 30 and 45 minutes of two tasks were swapped and still saved."""
    question = '請更新：整理小組報告資料剩30分鐘，完成資料結構練習剩45分鐘'
    assert codes([progress('P01', remaining=30), progress('P03', remaining=45)], question) == []
    found = check_actions([progress('P01', remaining=45), progress('P03', remaining=30)], state(), NO_FOCUS, question)
    assert [item['code'] for item in found] == ['swapped_between_tasks', 'swapped_between_tasks']
    assert all(item['revisable'] for item in found)
    assert '屬於「完成資料結構練習」' in found[0]['detail'] and '屬於「整理小組報告資料」' in found[1]['detail']


def test_deadline_and_importance_must_match_the_message():
    """Reported: asked for deadline 11/10 and importance 3, saved 11/20 and importance 1."""
    question = '請把複習統計學筆記的截止改成11/10，重要性3'
    wrong = edit('P06', deadline='2026-11-20T23:59:00+08:00', importance=1)
    assert codes([wrong], question) == ['deadline_mismatch', 'importance_mismatch']
    assert codes([edit('P06', deadline='2026-11-10T23:59:00+08:00', importance=3)], question) == []
    assert codes([edit('P06', importance=3)], question) == ['missing_requested_field']
    # A stated time must match too; a change the student never asked for is not accepted.
    assert codes([edit('P06', deadline='2026-11-10T12:00:00+08:00')], '請把複習統計學筆記截止改成11/10 23:59') == [
        'deadline_mismatch']
    assert codes([edit('P06', remaining_minutes=20, importance=3)], '請把複習統計學筆記剩餘改成20分鐘') == [
        'unrequested_change']


def test_finished_inside_a_task_name_is_not_a_completion_command():
    question = '請把完成資料結構練習改成剩30分鐘'
    assert codes([progress('P03', remaining=30), status('P03', 'done')], question) == ['status_without_request']
    assert codes([status('P03', 'done')], '請把P03標記完成') == []
    assert codes([progress('P03', remaining=0)], '請把P03標記完成') == ['missing_requested_field']
    assert codes([status('P01', 'done')], '我完成整理小組報告資料了') == []
    assert not mutation_requested('我想知道完成資料結構練習的期限', names=['完成資料結構練習'])
    assert mutation_requested('我完成整理小組報告資料了', names=['整理小組報告資料'])


def test_a_requested_field_the_model_left_out_is_not_reported_as_consistent():
    """Reported: asked for 「已做30、剩90」, only 30 was saved, remaining stayed 75, receipt said consistent."""
    question = '請把完成資料結構練習更新為已做30、剩90'
    actions = [progress('P03', completed=30)]
    found = check_actions(actions, state(), NO_FOCUS, question)
    assert [item['code'] for item in found] == ['missing_requested_field']
    assert '預估剩餘分鐘為 90' in found[0]['detail']
    with pytest.raises(ClarificationNeeded, match='沒有提出這項變更'):
        verify_actions(actions, state(), NO_FOCUS, question)
    # Even if such a write were saved, the receipt lists the unhandled field instead of "consistent".
    before = state()['tasks']
    saved = dict(next(t for t in before if t['task_id'] == 'P03'), completed_minutes=30)
    checks = verify_saved(actions, [saved], before, question)
    receipt = saved_update_receipt([saved], tasks=before, checks=checks)
    assert '保存值與要求一致' not in receipt and '要求 預估剩餘分鐘=90：本輪未處理' in receipt
    both = [progress('P03', completed=30, remaining=90)]
    saved = dict(saved, remaining_minutes=90, status='in_progress')
    assert '保存值與要求一致' in saved_update_receipt([saved], tasks=before, checks=verify_saved(both, [saved], before, question))


def test_the_second_named_task_cannot_be_dropped():
    question = '請更新：整理小組報告資料剩30分鐘，完成資料結構練習剩45分鐘'
    found = check_actions([progress('P01', remaining=30)], state(), NO_FOCUS, question)
    assert [(item['code'], item['task_id']) for item in found] == [('missing_requested_field', 'P03')]


def test_a_course_name_that_looks_like_a_task_fragment_is_not_a_target():
    # 「資料結構」 is a fragment of 「完成資料結構練習」, but this message imports a course assignment.
    question = '請幫我把資料結構作業三匯入待辦，預估120分鐘，重要性3'
    imported = {'tool': 'import_course_task', 'arguments': {'assignment_id': 'C01-HW3', 'estimated_minutes': 120,
                                                             'importance': 3, 'deadline': '2026-11-13T12:00:00+08:00'}}
    assert codes([imported], question) == []


def test_import_deadline_is_checked_against_the_correction_notice():
    from tronclass.answer_check import evidence_facts
    from tronclass.mcp_bridge import call_mcp
    work = call_mcp(Settings(), 'course_work', {'course_id': None})[0]
    deadlines = evidence_facts([{'tool': 'course_work', **work}])['deadlines']
    question = '請幫我把資料結構作業三匯入待辦，預估120分鐘，重要性3'

    def imported(deadline):
        return [{'tool': 'import_course_task', 'arguments': {'assignment_id': 'C01-HW3', 'estimated_minutes': 120,
                                                              'importance': 3, 'deadline': deadline}}]
    assert check_actions(imported('2026-11-13T12:00:00+08:00'), state(), NO_FOCUS, question,
                         course_deadlines=deadlines) == []
    for outdated in ('2026-11-13T23:59:00+08:00', '2026-11-06T23:59:00+08:00'):
        found = check_actions(imported(outdated), state(), NO_FOCUS, question, course_deadlines=deadlines)
        assert [item['code'] for item in found] == ['deadline_mismatch'] and 'A04' in found[0]['detail']


def test_ambiguous_targets_are_for_the_student_and_wrong_picks_for_the_model():
    found = check_actions([status('P03', 'done')], state(), NO_FOCUS, '請把這件任務標記完成')
    assert [(item['code'], item['revisable']) for item in found] == [('no_target', False)]
    found = check_actions([progress('P06', remaining=30)], state(), NO_FOCUS, '請把資料結構練習改成剩餘30分鐘')
    assert [(item['code'], item['revisable']) for item in found] == [('wrong_target', True)]


def test_parsed_request_masks_names_and_binds_each_value():
    request = parse_request('請更新：整理小組報告資料剩30分鐘，完成資料結構練習剩45分鐘，截止11/13（五）中午 12:00',
                            state()['tasks'])
    assert request.tasks['P01'].fields['remaining_minutes'] == {30}
    assert request.tasks['P03'].fields['remaining_minutes'] == {45}
    assert request.tasks['P03'].deadlines == [(None, 11, 13, (12, 0))] and request.tasks['P03'].deadline_requested
    assert not request.tasks['P03'].finished  # 「完成」 belongs to the name
    assert request.strong == {'P01', 'P03'}
