"""Plans report saved facts without inferring past work or tomorrow's feasibility."""
import asyncio
import json
from copy import deepcopy

import pytest

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError
from tronclass.mcp_bridge import McpGateway
from tronclass.planning import PlannerRepository, build_plan
from tronclass.plan_response import render_plan


NOW = '2026-10-31T09:00:00+08:00'
DAY = '2026-10-31'


def slot(day, begin, end):
    return dict(start_at=f'{day}T{begin}:00+08:00', end_at=f'{day}T{end}:00+08:00')


def task(key, minutes, **fields):
    return dict(task_id=key, title=key, estimated_minutes=minutes, importance=2,
                deadline='2026-11-01T18:00:00+08:00', dependencies=[],
                source='personal', status='pending', **fields)


def test_plan_reports_existing_progress_and_done_status_without_writing():
    tasks = [task('logged', 120, completed_minutes=30, remaining_minutes=60),
             dict(task('legacy-done', 15), status='done')]
    original = deepcopy(tasks)
    plan = build_plan(tasks, [slot(DAY, '18:00', '19:00')], DAY, NOW, 60)
    facts = {row['task_id']: row for row in plan['recorded_progress']}
    assert facts['logged']['completed_minutes'] == 30
    assert facts['logged']['remaining_minutes'] == 60
    assert facts['legacy-done']['completed_minutes'] == 0
    assert facts['legacy-done']['status'] == 'done'
    assert tasks == original


def test_future_slot_starting_at_deadline_provides_zero_minutes():
    tasks = [task('A', 60), dict(task('B', 60), dependencies=['A'])]
    plan = build_plan(tasks, [slot(DAY, '18:00', '19:00'),
                             slot('2026-11-01', '18:00', '19:00')], DAY, NOW, 60)
    evidence = plan['unscheduled'][0]['future_capacity']
    assert evidence['registered_minutes'] == 0
    assert evidence['needed_minutes'] == 60
    assert evidence['status'] == 'insufficient_registered_time'


def test_overlapping_future_slots_merge_and_clip_at_deadline_without_promising_success():
    slots = [slot(DAY, '18:00', '19:00'), slot('2026-11-01', '16:30', '17:30'),
             slot('2026-11-01', '17:00', '19:00')]
    tasks = [task('A', 60), dict(task('B', 60), dependencies=['A']),
             dict(task('C', 60), dependencies=['A'])]
    original = deepcopy(slots)
    plan = build_plan(tasks, slots, DAY, NOW, 60)
    for row in plan['unscheduled']:
        assert row['future_capacity']['registered_minutes'] == 90
        # Both share these 90 minutes; each being shorter proves no joint feasibility.
        assert row['future_capacity']['status'] == 'not_verified'
    assert slots == original


def test_pure_plan_renders_actual_mcp_evidence_without_a_second_model_explanation():
    settings = Settings()
    from tronclass.planning import planner_path
    repo = PlannerRepository(planner_path(), settings.student_id)
    logged = repo.add_task('測試統計練習', 120, 2, None, 'personal', [])
    repo.update_task(logged['task_id'], {'completed_minutes':30, 'remaining_minutes':60,
                                       'progress_note':'還有最後兩題'})
    repo.add_slot('2026-11-01T18:00:00+08:00', '2026-11-01T19:00:00+08:00')
    before = repo.state()
    requests = []

    class Model:
        def complete(self, messages, *, response_schema=None):
            requests.append(messages)
            assert response_schema, 'Pure plans must use actual tool facts directly.'
            return Completion(json.dumps({'calls':[{'tool':'task_plan','course_id':None,
                'date':DAY, 'time_budget_minutes':60}], 'reply':''}), 'fixture', {})

    result = create_backend(settings, client=Model()).answer(AnswerRequest(
        '依保存待辦安排今晚60分鐘，列出時間與理由、未安排原因，區分預計與實際。',
        settings.student_id, NOW))
    assert len(requests) == 1 and result.metadata['model_calls'] == 2  # + the reviewer agent's check of the plan
    assert result.metadata['answer_source'] == 'task_plan'
    assert result.metadata['updates'] == []
    assert result.tool_calls[0]['tool'] == 'task_plan'
    assert repo.state() == before
    for text in ('18:00', '18:45', '19:00', '整理小組報告資料', '製作小組報告投影片', '完成資料結構練習', '等待組員回傳訪談紀錄', '閱讀課程公告',
                 '30', '還有最後兩題', '部分', '本輪未修改', '0 分鐘', '60 分鐘',
                 '不能保證', '未記錄投入'):
        assert text in result.answer
    assert '尚無任何實際完成' not in result.answer
    assert '明天一定來得及' not in result.answer
    assert '| 完成資料結構練習 | 0 分鐘 | 75 分鐘 | 待辦 |' in result.answer
    assert '| 測試統計練習 | 30 分鐘 | 60 分鐘 | 進行中 | 還有最後兩題 |' in result.answer
    assert '| 閱讀課程公告 | 0 分鐘 | 0 分鐘 | 已完成 |' in result.answer
    assert logged['task_id'] not in result.answer
    assert [item['task_id'] for item in result.metadata['tool_results'][0]['scheduled']] == ['P01', 'P03']
    assert [stage['stage'] for stage in result.metadata['stages']] == ['planning', 'plan_review']


def test_mixed_plan_and_other_query_keeps_model_explanation_and_evidence_constraints():
    settings = Settings()
    requests = []

    class Model:
        def complete(self, messages, *, response_schema=None):
            requests.append(messages)
            if response_schema:
                return Completion(json.dumps({'calls':[
                    {'tool':'task_plan','course_id':None,'date':DAY,'time_budget_minutes':60},
                    {'tool':'announcements','course_id':'C02'}], 'reply':''}), 'fixture', {})
            assert 'updates 為空只表示本輪沒有保存變更' in messages[0]['content']
            assert '不能保證截止前可完成' in messages[0]['content']
            return Completion('依公告與排程回覆。', 'fixture', {})

    result = create_backend(settings, client=Model()).answer(AnswerRequest(
        '安排今晚60分鐘並查看統計課公告。', settings.student_id, NOW))
    assert len(requests) == 2 and result.metadata['model_calls'] == 4  # each stage also has its reviewer request
    assert result.metadata['answer_source'] == 'model'
    assert result.answer == '依公告與排程回覆。'


def test_real_stdio_mcp_returns_saved_progress_and_deadline_capacity_evidence():
    settings = Settings()
    from tronclass.planning import planner_path
    repo = PlannerRepository(planner_path(), settings.student_id)
    repo.update_task('P03', {'completed_minutes':30, 'remaining_minutes':75})
    repo.add_slot('2026-11-01T18:00:00+08:00', '2026-11-01T19:00:00+08:00')
    before = repo.state()

    async def run():
        async with McpGateway(settings, in_process=False) as gateway:
            plan = await gateway.call('task_plan', {'course_id':None, 'date':DAY,
                                                    'time_budget_minutes':60})
            p03 = next(x for x in plan['recorded_progress'] if x['task_id'] == 'P03')
            assert (p03['completed_minutes'], p03['remaining_minutes']) == (30, 75)
            p02 = next(x for x in plan['unscheduled'] if x['task_id'] == 'P02')
            assert p02['future_capacity']['registered_minutes'] == 0
            assert p02['future_capacity']['status'] == 'insufficient_registered_time'
    asyncio.run(run())
    assert repo.state() == before


def test_stale_persistent_mcp_plan_requests_restart_instead_of_guessing_progress():
    plan = build_plan([task('A', 60)], [slot(DAY, '18:00', '19:00')], DAY, NOW, 60)
    del plan['recorded_progress']
    with pytest.raises(ModelError, match='請重啟應用程式'):
        render_plan(plan)
