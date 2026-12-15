"""Self-reported knowledge/skills are evidence, not inferred mastery or completed work."""
import asyncio
from copy import deepcopy

import pytest
from streamlit.testing.v1 import AppTest

from tronclass.config import ROOT, Settings
from tronclass.mcp_bridge import McpGateway, call_mcp
from tronclass.planning import PlannerRepository, build_plan, revision
from tronclass.learning_actions import check_actions
from scripted_model import Scripted, ask, plan

NOW = '2026-10-31T09:00:00+08:00'
SLOTS = [dict(start_at='2026-10-31T18:00:00+08:00', end_at='2026-10-31T19:00:00+08:00')]


def profile(title='假設檢定', **extra):
    return {**dict(title=title, kind='knowledge', level=1, target_level=3,
                note='尚需練習選擇檢定方法', course_id='C02', active=True), **extra}


def save(repo, **changes):
    args = profile()
    args.update(changes)
    return repo._one('save_learning_profile', args)


def test_profile_persistence_history_student_isolation_and_idempotence(tmp_path):
    path = tmp_path / 'p.db'
    repo = PlannerRepository(path, 'A')
    first = save(repo)
    assert first['source'] == 'student_self_report' and len(first['history']) == 1
    second = save(repo, profile_id=first['profile_id'], level=2)
    assert [row['level'] for row in second['history']] == [1, 2]
    save(repo, profile_id=first['profile_id'], level=2)
    saved = PlannerRepository(path, 'A').state()['learning_profiles'][0]
    assert saved == second and 'recorded_at' in saved['history'][0]
    assert PlannerRepository(path, 'B').state()['learning_profiles'] == []
    with pytest.raises(ValueError):
        save(PlannerRepository(path, 'B'), profile_id=first['profile_id'])


@pytest.mark.parametrize('change', [dict(level=5), dict(level=True), dict(target_level=0),
                                 dict(kind='grade'), dict(note=123), dict(title=' '), dict(active=1)])
def test_invalid_profile_rolls_back_whole_batch(tmp_path, change):
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    args = profile(); args.update(change)
    before = repo.state()
    with pytest.raises(ValueError):
        repo.apply_updates([dict(tool='save_goal', arguments=dict(title='G', priority=2, course_id=None)),
                            dict(tool='save_learning_profile', arguments=args)])
    assert repo.state() == before


def test_duplicate_names_require_existing_identifier_and_unknown_is_not_zero(tmp_path):
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    first = save(repo, level=None)
    assert first['level'] is None
    with pytest.raises(ValueError):
        save(repo)
    assert len(repo.state()['learning_profiles']) == 1


def test_linked_gap_breaks_ties_without_overriding_urgency_goals_or_importance(tmp_path):
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    weak = save(repo)
    a = repo.add_task('先前一般任務', 30, 2, '2026-11-02T21:00:00+08:00', 'personal', [])
    b = repo.add_task('練習假設檢定', 30, 2, a['deadline'], 'personal', [])
    repo.update_task(b['task_id'], {'learning_profile_ids': [weak['profile_id']]})
    state = repo.state(); before = deepcopy(state)
    result = build_plan(state['tasks'], SLOTS, '2026-10-31', NOW, 30, learning_profiles=state['learning_profiles'])
    assert result['scheduled'][0]['task_id'] == b['task_id']
    assert result['scheduled'][0]['learning_context'][0]['gap'] == 2
    assert '自評' in result['scheduled'][0]['reason'] and repo.state() == before
    repo.update_task(a['task_id'], {'deadline': '2026-11-01T21:00:00+08:00'})
    result = build_plan(repo.state()['tasks'], SLOTS, '2026-10-31', NOW, 30, learning_profiles=state['learning_profiles'])
    assert result['scheduled'][0]['task_id'] == a['task_id']
    # Waiting tasks stay blocked even if their linked gap is high.
    repo.set_status(b['task_id'], 'waiting')
    result = build_plan(repo.state()['tasks'], SLOTS, '2026-10-31', NOW, 60, learning_profiles=state['learning_profiles'])
    assert b['task_id'] in {row['task_id'] for row in result['unscheduled']}


def test_task_completion_never_changes_self_assessment_and_links_are_scoped(tmp_path):
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    known = save(repo)
    task = repo.add_task('練習', 30, 2, None, 'personal', [], course_id='C01')
    with pytest.raises(ValueError):
        repo.update_task(task['task_id'], {'learning_profile_ids': [known['profile_id']]})
    with pytest.raises(ValueError):
        repo.update_task(task['task_id'], {'learning_profile_ids': ['foreign']})
    repo.update_task(task['task_id'], {'course_id': 'C02', 'learning_profile_ids': [known['profile_id']]})
    repo.set_status(task['task_id'], 'done')
    assert repo.state()['learning_profiles'][0] == known


def test_chat_guard_rejects_inferred_levels_wrong_topics_and_unrequested_links(tmp_path):
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    action = dict(tool='save_learning_profile', arguments=profile())
    focus = dict(candidates=[], confirmed=False)
    assert check_actions([action], repo.state(), focus, '請記錄統計學的假設檢定，知識自評1級、目標3級，尚需練習選擇檢定方法') == []
    for text in ('請記錄我做了30分鐘假設檢定', '請記錄線性代數知識自評1級、目標3級',
                 '請記錄假設檢定考了90分'):
        assert check_actions([action], repo.state(), focus, text)


def test_profile_tools_over_real_stdio(tmp_path):
    async def run():
        async with McpGateway(Settings(), in_process=False, planner_db_path=tmp_path / 'stdio.db') as gateway:
            assert gateway.tools['learning_profile'].annotations.read_only_hint is True
            saved = await gateway.call('save_learning_profile', profile())
            result = await gateway.call('learning_profile', {'course_id': 'C02'})
            assert result['records'][0] == saved and result['field_semantics']['level']['value_kind'] == 'self_report'
            with pytest.raises(Exception):
                await gateway.call('save_learning_profile', profile(course_id='FOREIGN'))
    asyncio.run(run())


def test_profile_forms_save_link_and_reload():
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=25).run()
    app.text_input(key='profile_title_None').set_value('假設檢定')
    app.selectbox(key='profile_level_None').select(1)
    app.selectbox(key='profile_course_None').select('C02')
    next(b for b in app.button if b.label == '儲存知識與技能自評').click().run()
    assert not app.exception and not app.error
    state, _ = call_mcp(Settings(), 'planning_state')
    saved = state['learning_profiles'][0]
    app.selectbox(key='progress_task').select('P06').run()
    app.multiselect(key='profile_links_P06').set_value([saved['profile_id']])
    next(b for b in app.button if b.label == '儲存進度').click().run()
    state, _ = call_mcp(Settings(), 'planning_state')
    assert saved['profile_id'] in next(t for t in state['tasks'] if t['task_id'] == 'P06')['learning_profile_ids']
    assert not app.exception and not app.error


def test_profile_chat_save_then_read_uses_saved_evidence():
    args = profile()
    model = Scripted([plan(actions=[dict(tool='save_learning_profile', arguments=args)])])
    result = ask(model, '請記錄統計學的假設檢定，知識自評1級、目標3級，尚需練習選擇檢定方法')
    assert result.metadata['updates'][0]['level'] == 1 and '自評' in result.answer
    reader = Scripted([plan([{'tool': 'learning_profile', 'course_id': 'C02'}])], answers=['假設檢定自評1級，目標3級；是學生自評，尚需練習選擇檢定方法。'])
    result = ask(reader, '統計學的知識自評是什麼？')
    assert result.metadata['tool_results'][0]['records'][0]['level'] == 1


def test_existing_profile_updates_cannot_silently_clear_or_reassign_fields(tmp_path):
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    saved = save(repo)
    focus = dict(candidates=[], confirmed=False)
    for changes in (dict(note=''), dict(course_id=None), dict(active=False)):
        args = profile(profile_id=saved['profile_id'], **changes)
        assert check_actions([dict(tool='save_learning_profile', arguments=args)], repo.state(), focus,
                             '請更新假設檢定知識自評1級、目標3級', courses=[dict(course_id='C02', name='統計學')])


def test_unknown_inactive_and_unlinked_profiles_do_not_create_weakness(tmp_path):
    from tronclass.learning_profile import task_learning_context
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    unknown = save(repo, level=None)
    weak = save(repo, title='除錯', kind='skill', active=False, level=0)
    task = dict(learning_profile_ids=[unknown['profile_id'], weak['profile_id']])
    context = task_learning_context(task, repo.state()['learning_profiles'])
    assert len(context) == 1 and context[0]['gap'] is None
    assert task_learning_context({}, repo.state()['learning_profiles']) == []


def test_task_self_assessment_gap_yields_to_goals_and_importance(tmp_path):
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    weak = save(repo)
    due = '2026-11-02T21:00:00+08:00'
    a = repo.add_task('重要任務', 30, 3, due, 'personal', [])
    b = repo.add_task('弱項練習', 30, 2, due, 'personal', [], learning_profile_ids=[weak['profile_id']])
    def order():
        state = repo.state()
        return build_plan(state['tasks'], SLOTS, '2026-10-31', NOW, 30,
                          goals=state['goals'], learning_profiles=state['learning_profiles'])['scheduled'][0]['task_id']
    assert order() == a['task_id']
    repo.update_task(a['task_id'], {'importance': 2})
    goal = repo.save_goal('優先目標', 3)
    repo.update_task(a['task_id'], {'goal_ids': [goal['goal_id']]})
    assert order() == a['task_id']


def test_profile_history_stale_revision_and_mutation_replay(tmp_path):
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    before = revision(repo.state())
    action = dict(tool='save_learning_profile', arguments=profile())
    saved = repo.apply_updates([action], before, 'once')
    assert repo.apply_updates([action], before, 'once') == saved
    assert len(repo.state()['learning_profiles'][0]['history']) == 1
    with pytest.raises(ValueError):
        repo.apply_updates([dict(tool='save_goal', arguments=dict(title='G', priority=2, course_id=None))], before, 'other')


def test_chat_profile_reviewer_cannot_authorize_invented_level():
    action = dict(tool='save_learning_profile', arguments=profile(level=4))
    proposal = plan(actions=[action])
    model = Scripted([proposal, proposal])
    result = ask(model, '請記錄統計學的假設檢定，知識自評1級、目標3級，尚需練習選擇檢定方法')
    assert result.metadata['updates'] == [] and result.metadata['route'] == 'clarification'


def test_unchanged_or_empty_default_links_do_not_block_other_edits(tmp_path):
    from tronclass.learning_profile import profile_findings
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    action = dict(tool='add_personal_task', arguments=dict(learning_profile_ids=[]))
    assert profile_findings([action], '請新增一般待辦', repo.state()) == []


def test_link_receipt_names_the_saved_profile_without_leaking_identifiers(tmp_path):
    from tronclass.learning_actions import saved_update_receipt
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    saved = save(repo)
    task = repo.add_task('練習', 30, 2, None, 'personal', [], learning_profile_ids=[saved['profile_id']])
    text = saved_update_receipt([task], learning_profiles=[saved])
    assert '假設檢定' in text and saved['profile_id'] not in text


def test_profile_cannot_move_to_a_course_incompatible_with_linked_tasks(tmp_path):
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    saved = save(repo)
    repo.add_task('統計練習', 30, 2, None, 'personal', [], course_id='C02',
                  learning_profile_ids=[saved['profile_id']])
    before = repo.state()
    with pytest.raises(ValueError):
        save(repo, profile_id=saved['profile_id'], course_id='C01')
    assert repo.state() == before


def test_profile_level_bounds_are_enforced_by_discovered_schema():
    from jsonschema import Draft202012Validator
    from tronclass.learning_actions import action_schema
    async def run():
        async with McpGateway(Settings()) as gateway:
            schema = action_schema(gateway.tools)
            for change in (dict(level=True), dict(level=5), dict(target_level=0), dict(kind='grade')):
                action = dict(tool='save_learning_profile', arguments=profile(**change))
                assert list(Draft202012Validator(schema).iter_errors([action]))
    asyncio.run(run())


def test_old_database_is_extended_without_rewriting_existing_task_rows(tmp_path):
    import json
    import sqlite3
    path = tmp_path / 'legacy.db'
    original = dict(task_id='legacy', title='原有任務', estimated_minutes=30, importance=2,
                    deadline=None, source='personal', dependencies=[], status='pending')
    encoded = json.dumps(original)
    with sqlite3.connect(path) as con:
        con.execute('CREATE TABLE tasks(student_id TEXT,task_id TEXT,data TEXT,PRIMARY KEY(student_id,task_id))')
        con.execute('INSERT INTO tasks VALUES (?,?,?)', ('A', 'legacy', encoded))
    repo = PlannerRepository(path, 'A')
    assert repo.state()['learning_profiles'] == []
    assert repo.state()['tasks'][0]['learning_profile_ids'] == []
    with sqlite3.connect(path) as con:
        assert con.execute('SELECT data FROM tasks').fetchone()[0] == encoded


def test_chat_profile_cannot_omit_the_explicitly_named_course(tmp_path):
    repo = PlannerRepository(tmp_path / 'p.db', 'A')
    action = dict(tool='save_learning_profile', arguments=profile(course_id=None))
    assert check_actions([action], repo.state(), dict(candidates=[], confirmed=False),
                         '請記錄統計學的假設檢定，知識自評1級、目標3級，尚需練習選擇檢定方法',
                         courses=[dict(course_id='C02', name='統計學')])
