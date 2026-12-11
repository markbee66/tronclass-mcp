"""The project scenario, end to end with a scripted model: every turn's roles, permissions and results.

1 corrected deadline -> 2 import the assignment -> 3 two-hour plan -> 4 progress update
-> 5 recall the earlier plan -> 6 workload check. The real-model run of the same script is manual.
The reviewer agent runs for real here: the scripted model also answers its requests (it approves).
"""
import json

import pytest
from dataclasses import asdict
from itertools import groupby

from tronclass.agents import ORDER
from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion
from tronclass.mcp_bridge import call_mcp
from tronclass.plan_recall import saved_plans

KEEP = {'candidates': [], 'confirmed': False}
SCRIPT = [
    ('資料結構作業三現在的截止時間是什麼？',
     {'calls': [{'tool': 'assignments', 'course_id': 'C01'}, {'tool': 'announcements', 'course_id': 'C01'}]},
     '依 A04 更正公告，作業三截止時間為 2026-11-13 12:00。'),
    ('請幫我把資料結構作業三匯入待辦，預估120分鐘，重要性3',
     {'calls': [], 'actions': [{'tool': 'import_course_task', 'arguments': {
         'assignment_id': 'C01-HW3', 'estimated_minutes': 120, 'importance': 3,
         'deadline': '2026-11-13T12:00:00+08:00'}}]}, None),
    ('我今天只有兩小時，應該先做什麼？',
     {'calls': [{'tool': 'task_plan', 'course_id': None, 'date': '2026-10-31', 'time_budget_minutes': 120}]}, None),
    ('整理小組報告資料已做30分鐘，剩餘15分鐘，請幫我更新進度',
     {'calls': [], 'actions': [{'tool': 'update_task_progress', 'arguments': {
         'task_id': 'P01', 'completed_minutes': 30, 'remaining_minutes': 15, 'progress_note': None}}]}, None),
    ('你剛剛排了什麼？', {'calls': [], 'recall_plan_ref': 1, 'focus_action': 'retain'}, None),
    ('這週工作量排得完嗎？', {'calls': [{'tool': 'workload_overview', 'course_id': None, 'date': None}]}, None),
]
PLAN = ['context', 'planner', 'plan_checker', 'plan_reviewer']
ROLES = [
    PLAN + ['retriever', 'answerer', 'answer_checker', 'answer_reviewer'],
    PLAN + ['write_guard', 'writer', 'renderer'],
    PLAN + ['retriever', 'renderer'],
    PLAN + ['write_guard', 'writer', 'renderer'],
    PLAN + ['renderer'],
    PLAN + ['retriever', 'renderer'],
]
APPROVE = json.dumps({'verdict': 'approve', 'issues': []})


class Script:
    def __init__(self):
        self.turn, self.requests = None, []

    def complete(self, messages, *, response_schema=None):
        question, plan, answer = SCRIPT[self.turn]
        reviewing = bool(response_schema) and 'verdict' in response_schema['properties']
        self.requests.append((self.turn, 'review' if reviewing else 'plan' if response_schema else 'answer'))
        if reviewing:
            return Completion(APPROVE, 'fixture', {})
        if response_schema:
            return Completion(json.dumps({'reply': '', 'focus_action': 'clear', 'focus': KEEP, **plan},
                                         ensure_ascii=False), 'fixture', {})
        return Completion(answer, 'fixture', {})


def run_scenario():
    settings, model = Settings(), Script()
    backend = create_backend(settings, client=model)
    history, records, results = [], [], []
    for turn, (question, _, _) in enumerate(SCRIPT):
        model.turn = turn
        result = backend.answer(AnswerRequest(question, settings.student_id, settings.reference_time,
                                              history=list(history), saved_plans=saved_plans(records)))
        history += [{'role': 'user', 'content': question}, {'role': 'assistant', 'content': result.answer}]
        records.append({'result': asdict(result)})
        results.append(result)
    return results, model


@pytest.mark.review_agent
def test_project_scenario_runs_each_role_in_order_with_its_own_tools():
    results, model = run_scenario()
    # Model requests: planning and its review every turn; answering and its review only for the first
    # (the rest are program-rendered).
    assert model.requests == [(0, 'plan'), (0, 'review'), (0, 'answer'), (0, 'review'),
                              *((turn, kind) for turn in range(1, 6) for kind in ('plan', 'review'))]
    assert [result.metadata['model_calls'] for result in results] == [4, 2, 2, 2, 2, 2]
    assert all(result.metadata['revisions'] == 0 for result in results)
    for turn, result in enumerate(results):
        steps = result.metadata['collaboration']
        assert [role for role, _ in groupby(step['role'] for step in steps)] == ROLES[turn], turn
        positions = [ORDER.index(step['role']) for step in steps]
        assert positions == sorted(positions), turn
        assert all(step['decision'] == 'allowed' and step['outcome'] == 'succeeded' for step in steps), turn
        for step in steps:
            if step['tool']:
                assert step['role'] in {'context', 'retriever', 'writer'}, step
            if step['role'] == 'writer':
                assert step['tool'] == 'apply_learning_updates'
            if step['role'] in {'planner', 'answerer', 'plan_reviewer', 'answer_reviewer'}:
                assert step['tool'] is None and step['seconds'] is not None


def test_project_scenario_intermediate_results():
    results, _ = run_scenario()
    deadline, imported, plan, progress, recall, workload = results
    retrieved = [step for step in deadline.metadata['collaboration'] if step['role'] == 'retriever']
    assert [(s['tool'], s['summary']['input']) for s in retrieved] == [
        ('assignments', {'course_id': 'C01'}), ('announcements', {'course_id': 'C01'})]
    assert deadline.answer.startswith('依 A04 更正公告')

    guard = next(s for s in imported.metadata['collaboration'] if s['role'] == 'write_guard')
    writer = next(s for s in imported.metadata['collaboration'] if s['role'] == 'writer')
    assert guard['summary']['actions'] == ['import_course_task']
    new_task = imported.metadata['updates'][0]['task_id']
    assert writer['summary']['saved'] == [new_task]
    state = call_mcp(Settings(), 'planning_state')[0]
    assert next(t for t in state['tasks'] if t['task_id'] == new_task)['assignment_id'] == 'C01-HW3'

    assert plan.metadata['answer_source'] == 'task_plan'
    assert next(s for s in plan.metadata['collaboration'] if s['role'] == 'renderer')['action'] == 'task_plan'

    guard = next(s for s in progress.metadata['collaboration'] if s['role'] == 'write_guard')
    assert guard['summary']['targets'] == ['P01']
    p01 = next(t for t in call_mcp(Settings(), 'planning_state')[0]['tasks'] if t['task_id'] == 'P01')
    assert (p01['completed_minutes'], p01['remaining_minutes']) == (30, 15)

    assert recall.metadata['route'] == 'recall' and '引用第 3 則回答的原排程' in recall.answer
    assert '| 整理小組報告資料 | 0 分鐘 | 45 分鐘 |' in recall.answer  # progress as saved with that plan

    assert workload.metadata['answer_source'] == 'workload_overview'
    assert '工作負擔分析' in workload.answer
