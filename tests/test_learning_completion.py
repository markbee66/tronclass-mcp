import asyncio
import json
from copy import deepcopy

import pytest

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError
from tronclass.mcp_bridge import McpGateway
from tronclass.planning import PlannerRepository, build_plan, revision

NOW = '2026-10-31T09:00:00+08:00'
DAY = '2026-10-31'
SLOTS = [{'start_at': '2026-10-31T18:00:00+08:00', 'end_at': '2026-10-31T19:00:00+08:00'}]


def task(key, minutes=30, due='2026-11-07T21:00:00+08:00', deps=()):
    return dict(task_id=key, title=key, estimated_minutes=minutes, deadline=due,
                dependencies=list(deps), status='pending', importance=2, source='personal')


def test_dependency_chain_inherits_urgent_deadline():
    tasks = [task('A'), task('B', due='2026-10-31T21:00:00+08:00', deps=['A']),
             task('C', due='2026-11-01T21:00:00+08:00')]
    plan = build_plan(tasks, SLOTS, DAY, NOW, 60)
    assert [t['task_id'] for t in plan['scheduled']] == ['A', 'B']
    assert plan['total_minutes'] == 60


def test_partial_schedule_does_not_complete_dependency_or_persist_progress():
    tasks = [task('A', 120), task('B', deps=['A'])]
    original = deepcopy(tasks)
    plan = build_plan(tasks, SLOTS, DAY, NOW, 60)
    assert [t['task_id'] for t in plan['scheduled']] == ['A']
    assert plan['scheduled'][0]['minutes'] == 60
    assert plan['scheduled'][0]['remaining_after_plan'] == 60
    assert plan['scheduled'][0]['partial'] is True
    assert 'B' in {t['task_id'] for t in plan['unscheduled']}
    assert tasks == original


def test_missing_dependency_cycle_and_waiting_do_not_gain_urgent_priority():
    tasks = [task('A', deps=['B']), task('B', deps=['A']), task('missing', deps=['X']), task('ok')]
    plan = build_plan(tasks, SLOTS, DAY, NOW, 60)
    assert [t['task_id'] for t in plan['scheduled']] == ['ok']
    assert len(plan['unscheduled']) == 3


def test_progress_and_goals_survive_reopen_and_are_student_scoped(tmp_path):
    path = tmp_path / 'planner.db'
    repo = PlannerRepository(path, 'OTHER')
    goal = repo.save_goal('統計期末及格', 3, 'C02')
    item = repo.add_task('統計作業', 120, 2, None, 'personal', [], course_id='C02')
    repo.update_task(item['task_id'], {'completed_minutes': 30, 'remaining_minutes': 90})
    state = PlannerRepository(path, 'OTHER').state()
    assert state['tasks'][0]['remaining_minutes'] == 90
    assert state['tasks'][0]['completed_minutes'] == 30
    assert state['goals'][0]['goal_id'] == goal['goal_id']
    assert PlannerRepository(path, 'ANOTHER').state()['goals'] == []
    with pytest.raises(ValueError):
        PlannerRepository(path, 'ANOTHER').update_task(item['task_id'], {'remaining_minutes': 0})


def test_goal_changes_tie_break_and_explanation_without_overriding_urgent_work():
    a, b, urgent = task('A'), task('B'), task('urgent', due='2026-10-31T21:00:00+08:00')
    b['course_id'] = 'C02'
    goal = dict(goal_id='G', title='統計及格', priority=3, course_id='C02', active=True)
    plan = build_plan([a,b,urgent], SLOTS, DAY, NOW, 60, goals=[goal])
    assert [t['task_id'] for t in plan['scheduled']] == ['urgent', 'B']
    assert '統計及格' in plan['scheduled'][1]['reason']


def test_updates_are_atomic_and_reject_invalid_progress(tmp_path):
    repo = PlannerRepository(tmp_path / 'p.db', 'OTHER')
    item = repo.add_task('A', 120, 2, None, 'personal', [])
    before = repo.state()
    with pytest.raises(ValueError):
        repo.apply_updates([{'tool':'save_goal','arguments':{'title':'目標','priority':2,'course_id':None}},
                            {'tool':'update_task','arguments':{'task_id':item['task_id'],'changes':{'remaining_minutes':-1}}}])
    assert repo.state() == before
    with pytest.raises(ValueError):
        repo.update_task(item['task_id'], {'student_id':'ANOTHER'})
    repo.set_status(item['task_id'], 'done')
    assert repo.state()['tasks'][0]['remaining_minutes'] == 0
    repo.set_status(item['task_id'], 'pending')
    assert repo.state()['tasks'][0]['remaining_minutes'] == 120


def test_course_work_import_keeps_evidence_and_is_idempotent():
    async def run():
        async with McpGateway(Settings()) as gateway:
            work = await gateway.call('course_work', {'course_id':'C02'})
            hw = next(x for x in work['records'] if x['assignment_id']=='C02-HW3')
            assert any(a['announcement_id']=='A06' for a in hw['announcements'])
            assert hw['registered_task_id'] is None
            args = {'assignment_id':'C02-HW3','estimated_minutes':120,'importance':3,
                    'deadline':'2026-11-05T13:40:00+08:00'}
            item = await gateway.call('import_course_task', args)
            again = await gateway.call('import_course_task', args)
            assert item['task_id'] == again['task_id']
            assert item['assignment_id'] == 'C02-HW3' and item['remaining_minutes'] == 120
            assert any(a['announcement_id']=='A06' for a in item['course_evidence']['announcements'])
            rows = await gateway.call('assignments', {'course_id':'C02'})
            assert any(a['announcement_id']=='A06' for a in rows['official_announcements'])
    asyncio.run(run())


def test_conversation_writes_progress_then_queries_fresh_plan_with_two_model_calls():
    requests = []
    class Model:
        def complete(self, messages, *, response_schema=None):
            requests.append(messages)
            if response_schema:
                return Completion(json.dumps({'calls':[{'tool':'task_plan','course_id':None,'date':DAY,'time_budget_minutes':60}],
                  'reply':'', 'actions':[{'tool':'update_personal_task','arguments':{'task_id':'P03','changes':{'remaining_minutes':45,'completed_minutes':30}}}]}), 'fixture', {})
            data = json.loads(messages[0]['content'].split('<course_data>\n')[1].split('\n</course_data>')[0])
            assert data['updates'][0]['remaining_minutes'] == 45
            assert data['tool_results'][0]['total_minutes'] <= 60
            return Completion('已保存剩餘 45 分鐘；以下為預計安排。', 'fixture', {})
    s = Settings()
    result = create_backend(s, client=Model()).answer(AnswerRequest('請將 P03 更新為已做30分鐘、剩餘45分鐘，再排今晚60分鐘', s.student_id, NOW))
    assert len(requests) == 2
    assert result.metadata['updates'][0]['remaining_minutes'] == 45
    assert result.metadata['stages'][0]['request_seconds'] >= 0
    assert result.metadata['tool_results'][0]['total_minutes'] <= 60


@pytest.mark.parametrize('question', ['我還有什麼任務？', '如果把P03改成已完成會怎樣？', '不要修改P03，先說明狀態'])
def test_read_or_hypothetical_question_cannot_execute_model_writes(question):
    class Model:
        def complete(self, messages, *, response_schema=None):
            return Completion(json.dumps({'calls':[], 'reply':'完成', 'actions':[{'tool':'set_task_status','arguments':{'task_id':'P03','status':'done'}}]}), 'fixture', {})
    s = Settings()
    with pytest.raises(ModelError):
        create_backend(s, client=Model()).answer(AnswerRequest(question, s.student_id, NOW))


def test_grade_overview_distinguishes_published_weight_from_earned_points():
    async def run():
        async with McpGateway(Settings()) as gateway:
            result = await gateway.call('grade_overview', {'course_id':'C03'})
            row = result['records'][0]
            assert row['published_weight_percent'] == 30
            assert row['earned_points'] == 27.5
            assert row['final_grade'] is None
    asyncio.run(run())


def test_stale_write_is_rejected_and_retry_receipt_prevents_duplicate_tasks(tmp_path):
    repo=PlannerRepository(tmp_path/'p.db','OTHER')
    before=revision(repo.state())
    args=dict(title='新的讀書工作',estimated_minutes=30,importance=2,deadline=None,source='personal',dependencies=[])
    updates=[{'tool':'add_personal_task','arguments':args}]
    first=repo.apply_updates(updates,before,'request-1')
    assert repo.apply_updates(updates,before,'request-1') == first
    assert len(repo.state()['tasks'])==1
    with pytest.raises(ValueError,match='更新'):
        repo.apply_updates(updates,before,'request-2')
    assert len(repo.state()['tasks'])==1


def test_completed_minutes_alone_does_not_invent_remaining_work(tmp_path):
    repo=PlannerRepository(tmp_path/'p.db','OTHER')
    item=repo.add_task('作業',120,2,None,'personal',[])
    repo.update_task(item['task_id'],{'completed_minutes':30})
    assert repo.state()['tasks'][0]['remaining_minutes']==120


def test_actual_remaining_work_is_used_and_plan_does_not_write_it(tmp_path):
    repo=PlannerRepository(tmp_path/'p.db','OTHER')
    item=repo.add_task('作業',120,2,None,'personal',[])
    repo.update_task(item['task_id'],{'remaining_minutes':90,'completed_minutes':30})
    state=repo.state()
    plan=build_plan(state['tasks'],SLOTS,DAY,NOW,60)
    assert plan['scheduled'][0]['remaining_after_plan']==30
    assert repo.state()['tasks'][0]['remaining_minutes']==90


def test_server_rejects_foreign_course_and_cannot_forge_course_evidence():
    async def run():
        async with McpGateway(Settings()) as gateway:
            state=await gateway.call('planning_state',{})
            for action in [
                {'tool':'save_goal','arguments':{'title':'目標','priority':3,'course_id':'C99'}},
                {'tool':'add_personal_task','arguments':dict(title='偽造',estimated_minutes=30,importance=2,deadline=None,source='course',dependencies=[],assignment_id='C99-HW',course_evidence={})}]:
                with pytest.raises(ModelError):
                    await gateway.call('apply_learning_updates',{'updates':[action],'expected_revision':revision(state),'mutation_id':'bad'})
            assert await gateway.call('planning_state',{}) == state
    asyncio.run(run())


def test_zero_remaining_estimate_does_not_unlock_successor_without_completion():
    a,b=task('A'),task('B',deps=['A'])
    a['remaining_minutes']=0
    plan=build_plan([a,b],SLOTS,DAY,NOW,60)
    assert plan['scheduled']==[]


def test_partial_work_due_today_is_flagged_at_risk():
    plan=build_plan([task('A',120,'2026-10-31T19:00:00+08:00')],SLOTS,DAY,NOW,60)
    assert plan['scheduled'][0]['deadline_at_risk'] is True


def test_answer_failure_after_save_is_explicit_and_retry_does_not_add_twice(tmp_path):
    from tronclass.planning import planner_path
    args=dict(title='測試閱讀',estimated_minutes=30,importance=2,deadline=None,source='personal',dependencies=[],course_id=None,goal_ids=[])
    class Model:
        failed=False
        def complete(self,messages,*,response_schema=None):
            if response_schema:
                return Completion(json.dumps({'calls':[{'tool':'personal_tasks','course_id':None}],'reply':'','actions':[{'tool':'add_personal_task','arguments':args}]}),'fixture',{})
            if not self.failed:
                self.failed=True
                raise ModelError('模擬服務失敗')
            return Completion('已保存','fixture',{})
    s=Settings()
    backend=create_backend(s,client=Model())
    request=AnswerRequest('請新增一個閱讀任務，預估30分鐘',s.student_id,NOW)
    with pytest.raises(ModelError,match='已保存'):
        backend.answer(request)
    backend.answer(request)
    matches=[t for t in PlannerRepository(planner_path(),s.student_id).state()['tasks'] if t['title']=='測試閱讀']
    assert len(matches)==1
    # A separate submission/chat with identical wording is a new operation.
    backend.answer(AnswerRequest(request.question,s.student_id,NOW))
    matches=[t for t in PlannerRepository(planner_path(),s.student_id).state()['tasks'] if t['title']=='測試閱讀']
    assert len(matches)==2


def test_acceptance_dataset_has_twenty_cases_and_dry_run_makes_no_model_call(monkeypatch,capsys):
    from evaluation.run import main
    from tronclass.config import ROOT
    import tronclass.llm
    def forbidden(*args,**kwargs):
        raise AssertionError('dry-run不應呼叫模型')
    monkeypatch.setattr(tronclass.llm,'create_model_client',forbidden)
    assert main(['--cases',str(ROOT/'evaluation/cases.acceptance.json'),'--dry-run'])==0
    report=json.loads(capsys.readouterr().out)
    assert report['cases']==20 and report['model_calls_max']==20*5*6  # all 20 cases use the model; 5 repeats, up to 6 requests
