"""Existing-profile update regression from isolated remote-model acceptance."""
import asyncio
from copy import deepcopy
import json
from pathlib import Path

import pytest

from scripted_model import Scripted, ask, plan
from tronclass.config import Settings
from tronclass.learning_actions import check_actions, mutation_requested
from tronclass.mcp_bridge import McpGateway, call_mcp
from tronclass.planning import PlannerRepository, planner_path, revision

CASE = json.loads((Path(__file__).parent / 'fixtures/profile-update-rejection.json').read_text(encoding='utf-8'))
FOCUS = dict(candidates=[], confirmed=False)


def seed():
    repo = PlannerRepository(planner_path(), Settings().student_id)
    # Preserve exact profile IDs so the saved real model plans and history can be replayed unchanged.
    with repo.connect() as con:
        con.executemany('INSERT INTO learning_profiles VALUES (?,?,?)',
                        [(repo.student_id, p['profile_id'], json.dumps(p)) for p in CASE['profiles_before']])
    return repo


def update_action(repo):
    existing = next(p for p in repo.state()['learning_profiles'] if p['title'] == '資料庫正規化')
    args = {key: existing[key] for key in ('title', 'kind', 'level', 'target_level', 'note', 'active', 'profile_id')}
    args.update(level=3, target_level=4, note='更新測試')
    assert sorted(key for key in args if key != 'profile_id') == sorted(CASE['failed_operation_audit']['fields'])
    return dict(tool='save_learning_profile', arguments=args)


def assert_updated(repo, result):
    profiles = repo.state()['learning_profiles']
    assert len(profiles) == len(CASE['profiles_before'])
    saved = next(p for p in profiles if p['title'] == '資料庫正規化')
    assert (saved['level'], saved['target_level'], saved['note']) == (3, 4, '更新測試')
    assert [h['level'] for h in saved['history']] == [2, 3]
    assert result.metadata['updates'][0] == saved
    assert '可獨立運用' in result.answer and '更新測試' in result.answer
    assert '沒有可用的寫入工具' not in result.answer
    other = next(p for p in CASE['profiles_before'] if p['title'] != '資料庫正規化')
    assert next(p for p in profiles if p['profile_id'] == other['profile_id']) == other


def test_audited_optional_field_omission_updates_same_profile_and_history():
    repo = seed()
    question = '請更新我剛才登錄的資料庫正規化知識自評：目前level=3、target_level=4、備註更新為「更新測試」。'
    result = ask(Scripted([plan(actions=[update_action(repo)])]), question, history=CASE['history'])
    assert_updated(repo, result)


def test_saved_read_only_failure_is_sent_back_then_executes_the_update():
    repo = seed()
    # Replay the original read-only proposal; the model must supply the update on its one revision.
    model = Scripted([CASE['plans'][0], plan(actions=[update_action(repo)])])
    result = ask(model, CASE['question'], history=CASE['history'])
    assert_updated(repo, result)
    assert result.metadata['revisions'] == 1


def test_both_original_read_only_plans_cannot_claim_missing_write_tools():
    repo = seed(); before = repo.state()
    result = ask(Scripted(CASE['plans']), CASE['question'], history=CASE['history'])
    assert result.metadata['updates'] == [] and repo.state() == before
    assert '沒有可用的寫入工具' not in result.answer


@pytest.mark.parametrize('change', [dict(profile_id=None), dict(profile_id='unknown'),
                                  dict(level=4), dict(target_level=3), dict(title='別的項目')])
def test_update_only_cannot_create_or_write_wrong_values(change):
    repo = seed(); before = repo.state()
    action = update_action(repo); action['arguments'].update(change)
    assert check_actions([action], before, FOCUS, CASE['question'])
    result = ask(Scripted([plan(actions=[action]), plan(actions=[action])]), CASE['question'], history=CASE['history'])
    assert result.metadata['updates'] == [] and repo.state() == before


def test_real_stdio_batch_keeps_omitted_course_and_active_metadata():
    repo = seed()
    existing = next(p for p in repo.state()['learning_profiles'] if p['title'] == '資料庫正規化')
    repo._one('save_learning_profile', {**{key: existing[key] for key in ('title','kind','level','target_level','note','profile_id')}, 'course_id':'C02','active':False})
    action = update_action(repo); action['arguments'].pop('active')
    async def run():
        async with McpGateway(Settings(), in_process=False) as gateway:
            result = await gateway.call('apply_learning_updates', dict(updates=[action], expected_revision=revision(repo.state()), mutation_id='update-only'))
            saved = result['updates'][0]
            assert saved['course_id'] == 'C02' and saved['active'] is False
            assert saved['level'] == 3 and saved['target_level'] == 4
    asyncio.run(run())


@pytest.mark.parametrize('question,allowed', [
    ('請更新資料庫正規化知識自評，不要新增項目：目前自評設為3，目標程度設為4。', True),
    ('請不要更新資料庫正規化知識自評，也不要新增項目。', False),
    ('不要新增資料庫正規化知識自評。', False),
    ('如果要更新資料庫正規化知識自評，不要新增項目。', False),
    ('「請更新資料庫正規化知識自評，不要新增項目」', False),
])
def test_update_only_negation_does_not_authorize_other_operations(question, allowed):
    assert mutation_requested(question) is allowed


@pytest.mark.parametrize('question', ['請更新待辦「知識自評練習」已投入30分鐘', '請更新待辦知識自評練習已投入30分鐘'])
def test_task_progress_mentions_self_assessment_without_becoming_profile_update(question):
    repo = seed()
    task = repo.add_task('知識自評練習', 60, 2, None, 'personal', [])
    action = dict(tool='update_task_progress', arguments=dict(task_id=task['task_id'],
                  completed_minutes=30, remaining_minutes=None, progress_note=None))
    assert check_actions([action], repo.state(), FOCUS, question) == []


def test_wrong_existing_profile_identifier_is_blocked():
    repo = seed(); action = update_action(repo)
    other = next(p for p in repo.state()['learning_profiles'] if p['title'] != '資料庫正規化')
    action['arguments']['profile_id'] = other['profile_id']
    assert check_actions([action], repo.state(), FOCUS, CASE['question'])


def test_omitted_required_assessment_fields_are_not_filled_from_existing_record():
    repo = seed(); before = repo.state()
    action = update_action(repo); action['arguments'].pop('note')
    with pytest.raises(ValueError):
        repo.apply_updates([action])
    assert repo.state() == before


def test_topic_name_containing_update_does_not_authorize_a_forbidden_write():
    assert not mutation_requested('請不要新增知識自評「資料庫更新」，level=2，target_level=3。')
    assert not mutation_requested('請不要新增知識自評資料庫更新，level=2，target_level=3。')


def test_creation_of_topic_containing_update_is_not_forced_to_be_an_update():
    repo = seed()
    action = dict(tool='save_learning_profile', arguments=dict(title='資料庫更新', kind='knowledge',
                  level=2, target_level=3, note='', course_id=None, active=True))
    assert check_actions([action], repo.state(), FOCUS, '請新增知識自評資料庫更新，level=2，target_level=3。') == []
