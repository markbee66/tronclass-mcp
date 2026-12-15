"""Replay the actual planner outputs rejected during isolated live acceptance."""
import json
from pathlib import Path

import pytest

from scripted_model import Scripted, ask, plan
from tronclass.learning_actions import check_actions
from tronclass.planning import PlannerRepository

CASES = json.loads((Path(__file__).parent / 'fixtures/profile-chat-rejections.json').read_text(encoding='utf-8'))
COURSES = [dict(course_id='C02', name='統計學')]
FOCUS = dict(candidates=[], confirmed=False)


@pytest.mark.parametrize('case', CASES, ids=['named-levels', 'numeric-fields', 'explicit-kind-fields'])
def test_actual_planner_output_saves_the_values_the_student_provided(case):
    result = ask(Scripted([case['plan']]), case['question'], history=case['history'])
    saved = result.metadata['updates'][0]
    assert (saved['title'], saved['kind'], saved['level'], saved['target_level']) == ('假設檢定', 'knowledge', 2, 3)
    assert saved['note'] == '還需要練習選擇檢定方法' and saved['course_id'] == 'C02'
    assert len(saved['history']) == 1 and result.metadata['revisions'] == 0


@pytest.mark.parametrize('question', [
    '請新增知識自評：統計學的假設檢定，目前程度練習中，目標程度可獨立運用，還需要練習選擇檢定方法。',
    '請新增自評：假設檢定，course_id=C02，kind=knowledge，level=2，target_level=3，note=還需要練習選擇檢定方法。',
    '請記錄統計學的假設檢定知識自評二級、目標三級，還需要練習選擇檢定方法。',
])
def test_equivalent_current_message_wordings_are_accepted(tmp_path, question):
    state = PlannerRepository(tmp_path / 'p.db', 'A').state()
    action = CASES[0]['plan']['actions'][0]
    assert check_actions([action], state, FOCUS, question, courses=COURSES) == []


@pytest.mark.parametrize('replacement', [dict(level=3), dict(target_level=4), dict(kind='skill'),
                                          dict(title='線性代數'), dict(course_id='C01')])
def test_wrong_model_values_stay_blocked(tmp_path, replacement):
    action = json.loads(json.dumps(CASES[0]['plan']['actions'][0]))
    action['arguments'].update(replacement)
    state = PlannerRepository(tmp_path / 'p.db', 'A').state()
    assert check_actions([action], state, FOCUS, CASES[0]['question'], courses=COURSES)


def test_history_does_not_authorize_a_new_level_or_a_different_topic():
    proposal = json.loads(json.dumps(CASES[0]['plan']))
    question = '請更新統計學的假設檢定知識自評，目標可獨立運用，還需要練習選擇檢定方法。'
    result = ask(Scripted([proposal, proposal]), question, history=CASES[1]['history'])
    assert result.metadata['updates'] == []


def test_missing_profile_action_is_clarified_instead_of_claiming_tools_do_not_exist():
    proposal = plan(reply='只有查詢工具，沒有save_learning_profile。')
    result = ask(Scripted([proposal, proposal]), CASES[2]['question'], history=CASES[2]['history'])
    assert '只有查詢工具' not in result.answer
    assert result.metadata['updates'] == []


def test_do_not_only_query_does_not_negate_an_explicit_save_command():
    question = ('新增一筆自評，請執行保存，不要只查詢：title=假設檢定；kind=knowledge（知識）；'
                'course_id=C02（統計學）；level=2（練習中）；target_level=3（可獨立運用）；'
                'note=還需要練習選擇檢定方法；active=true。')
    result = ask(Scripted([CASES[0]['plan']]), question)
    assert result.metadata['updates'][0]['level'] == 2


@pytest.mark.parametrize('question', [
    '請不要保存假設檢定知識自評level=2，target_level=3',
    '如果假設檢定知識自評level=2，target_level=3，請保存',
    '「請保存假設檢定知識自評level=2，target_level=3」',
    '不要只查詢，也不要保存假設檢定知識自評level=2，target_level=3',
])
def test_actual_negations_hypotheticals_and_quotations_still_do_not_authorize_writes(question):
    from tronclass.learning_actions import mutation_requested
    assert not mutation_requested(question)


@pytest.mark.parametrize('question', [
    '請記錄統計學的假設檢定知識，level=3，target_level=2，還需要練習選擇檢定方法。',
    '請記錄統計學的假設檢定知識，level=5，target_level=3，還需要練習選擇檢定方法。',
    '請記錄統計學的假設檢定知識，備註「自評2級、目標3級，還需要練習選擇檢定方法」。',
    '請記錄統計學的假設檢定知識，目前程度練習中但自評3級，目標可獨立運用，還需要練習選擇檢定方法。',
])
def test_target_level_cannot_satisfy_current_level_and_conflicts_stay_blocked(tmp_path, question):
    state = PlannerRepository(tmp_path / 'p.db', 'A').state()
    assert check_actions(CASES[0]['plan']['actions'], state, FOCUS, question, courses=COURSES)
