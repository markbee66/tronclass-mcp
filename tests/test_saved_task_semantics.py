"""Saved estimates and plan predictions have distinct, transported contracts."""
import asyncio
import json

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion
from tronclass.mcp_bridge import McpGateway
from tronclass.planning import PlannerRepository, planner_path


def seed_duplicates(settings):
    repo = PlannerRepository(planner_path(), settings.student_id)
    tasks = []
    for remaining, note in ((90, '還有最後三題'), (60, '還有最後兩題')):
        task = repo.add_task('測試統計練習', 120, 2, None, 'personal', [])
        tasks.append(repo.update_task(task['task_id'], {
            'completed_minutes':30, 'remaining_minutes':remaining, 'progress_note':note}))
    return repo, tasks


def test_real_mcp_distinguishes_saved_remaining_from_prediction_and_unused_budget():
    settings = Settings()
    repo, tasks = seed_duplicates(settings)
    before = repo.state()

    async def run():
        async with McpGateway(settings, in_process=False) as gateway:
            saved = await gateway.call('personal_tasks', {'course_id':None})
            assert saved['record_type'] == 'saved_task_state'
            assert saved['field_semantics']['remaining_minutes']['value_kind'] == 'saved_estimate'
            assert '已保存' in gateway.tools['personal_tasks'].description
            rows = {t['task_id']:t for t in saved['records']}
            assert [rows[t['task_id']]['remaining_minutes'] for t in tasks] == [90, 60]
            assert all(rows[t['task_id']]['completed_minutes'] == 30 for t in tasks)
            assert all('remaining_after_plan' not in row for row in rows.values())
            plan = await gateway.call('task_plan', {'course_id':None, 'date':'2026-10-31',
                                                    'time_budget_minutes':60})
            semantics = plan['field_semantics']
            assert semantics['scheduled[].remaining_minutes']['value_kind'] == 'saved_estimate'
            assert semantics['scheduled[].remaining_after_plan']['value_kind'] == 'plan_prediction'
            assert semantics['remaining_minutes']['value_kind'] == 'unused_plan_budget'
            p03 = next(t for t in plan['scheduled'] if t['task_id'] == 'P03')
            assert (p03['remaining_minutes'], p03['remaining_after_plan']) == (75, 60)
            assert plan['remaining_minutes'] == 0
    asyncio.run(run())
    assert repo.state() == before


def test_saved_task_contract_reaches_answer_model_even_with_incorrect_prior_explanation():
    settings = Settings()
    repo, tasks = seed_duplicates(settings)
    before = repo.state()
    requests = []
    history = [{'role':'assistant', 'content':'remaining_minutes 是假設照計畫執行後剩餘，尚未保存。'}]

    class Model:
        def complete(self, messages, *, response_schema=None):
            requests.append(messages)
            assert messages[1:-1] == history
            if response_schema:
                return Completion(json.dumps({'calls':[{'tool':'personal_tasks','course_id':None}],
                                              'reply':''}), 'fixture', {})
            context = json.loads(messages[0]['content'].split('<course_data>\n')[1].split('\n</course_data>')[0])
            saved = context['tool_results'][0]
            assert saved['record_type'] == 'saved_task_state'
            assert saved['field_semantics']['remaining_minutes']['value_kind'] == 'saved_estimate'
            assert 'personal_tasks 的 remaining_minutes 是已保存的目前剩餘工時估計' in messages[0]['content']
            assert context['updates'] == []
            rows = {t['task_id']:t for t in saved['records']}
            assert [rows[t['task_id']]['remaining_minutes'] for t in tasks] == [90, 60]
            return Completion('兩筆目前已保存的剩餘估計為90、60分鐘，已記錄投入各30分鐘。', 'fixture', {})

    result = create_backend(settings, client=Model()).answer(AnswerRequest(
        '查詢所有「測試統計練習」，列出目前保存的工時與狀態，不要修改資料。',
        settings.student_id, settings.reference_time, history))
    assert len(requests) == 2 and result.metadata['model_calls'] == 4  # each stage also has its reviewer request
    assert result.metadata['updates'] == []
    assert result.tool_calls == [{'tool':'personal_tasks','course_id':None}]
    assert repo.state() == before
