import asyncio
import json

import pytest

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError
from tronclass.mcp_bridge import McpGateway
from tronclass.planning import PlannerRepository, planner_path


def test_progress_tool_is_discovered_with_required_fields_and_executes_over_stdio():
    async def run():
        async with McpGateway(Settings(), in_process=False) as gateway:
            tool = gateway.tools['update_task_progress']
            assert set(tool.input_schema['required']) == {'task_id','completed_minutes','remaining_minutes','progress_note'}
            from copy import deepcopy
            from tronclass.learning_actions import action_schema
            original = deepcopy(tool.input_schema)
            schema = action_schema(gateway.tools)
            exposed = next(v for v in schema['items']['anyOf'] if v['properties']['tool']['enum']==['update_task_progress'])
            assert exposed['properties']['arguments']['properties']==original['properties']
            assert exposed['properties']['arguments']['required']==original['required']
            assert tool.input_schema==original
            from tronclass.learning_actions import WRITE_TOOL_NAMES
            assert all('由網站' not in gateway.tools[name].description for name in WRITE_TOOL_NAMES)
            result = await gateway.call('update_task_progress', dict(task_id='P03', completed_minutes=30,
                remaining_minutes=45, progress_note='還有最後三題'))
            assert (result['completed_minutes'], result['remaining_minutes'], result['progress_note']) == (30,45,'還有最後三題')
    asyncio.run(run())


@pytest.mark.parametrize('quoted', [True,False])
def test_model_receives_real_mcp_contract_and_multiple_updates_are_preserved(quoted):
    seen = []
    class Model:
        def complete(self,messages,*,response_schema=None):
            seen.append(messages)
            assert response_schema is not None
            alternatives=response_schema['properties']['actions']['items']['anyOf']
            names={v['properties']['tool']['enum'][0] for v in alternatives}
            assert {'update_task_progress','update_personal_task','save_learning_goal','add_availability'} <= names
            assert 'update_task' not in names and 'save_goal' not in names
            return Completion(json.dumps({'calls':[], 'reply':'', 'actions':[
                {'tool':'update_task_progress','arguments':dict(task_id='P03',completed_minutes=30,remaining_minutes=45,progress_note='還有最後三題')},
                {'tool':'add_availability','arguments':dict(start_at='2026-11-01T18:00:00+08:00',end_at='2026-11-01T19:00:00+08:00')},
            ]}), 'fixture', {})
    s=Settings()
    note='「還有最後三題」' if quoted else '還有最後三題'
    question=f'請把P03更新為已投入30分鐘、剩餘45分鐘，剩餘工作說明是{note}，並新增明天18:00到19:00可用時段。'
    result=create_backend(s,client=Model()).answer(AnswerRequest(question,s.student_id,s.reference_time))
    assert len(result.metadata['updates'])==2 and len(seen)==1
    state=PlannerRepository(planner_path(),s.student_id).state()
    task=next(t for t in state['tasks'] if t['task_id']=='P03')
    assert task['progress_note']=='還有最後三題' and task['remaining_minutes']==45
    assert any(a['start_at']=='2026-11-01T18:00:00+08:00' for a in state['availability'])


def test_missing_progress_argument_rejects_whole_batch_before_any_save():
    s=Settings()
    repo=PlannerRepository(planner_path(),s.student_id)
    before=repo.state()
    class Model:
        def complete(self,messages,*,response_schema=None):
            return Completion(json.dumps({'calls':[],'reply':'','actions':[
                {'tool':'add_availability','arguments':dict(start_at='2026-11-01T18:00:00+08:00',end_at='2026-11-01T19:00:00+08:00')},
                {'tool':'update_task_progress','arguments':dict(task_id='P03',completed_minutes=30,progress_note='三題')}
            ]}),'fixture',{})
    with pytest.raises(ModelError):
        create_backend(s,client=Model()).answer(AnswerRequest('請更新P03進度並新增明天時段',s.student_id,s.reference_time))
    assert repo.state()==before


def test_real_stdio_batch_rolls_back_all_operations_when_later_target_is_invalid():
    from tronclass.planning import revision
    async def run():
        async with McpGateway(Settings(),in_process=False) as gateway:
            before=await gateway.call('planning_state',{})
            updates=[
                {'tool':'add_availability','arguments':dict(start_at='2026-11-01T18:00:00+08:00',end_at='2026-11-01T19:00:00+08:00')},
                {'tool':'update_task_progress','arguments':dict(task_id='missing-task',completed_minutes=30,remaining_minutes=90,progress_note='三題')},
            ]
            with pytest.raises(ModelError):
                await gateway.call('apply_learning_updates',dict(updates=updates,expected_revision=revision(before),mutation_id='failed-batch'))
            assert await gateway.call('planning_state',{})==before
    asyncio.run(run())


def test_old_tool_server_reports_restart_before_calling_model_or_saving(monkeypatch):
    original=McpGateway.__aenter__
    async def old_server(self):
        gateway=await original(self)
        gateway.tools.pop('update_task_progress',None)
        return gateway
    monkeypatch.setattr(McpGateway,'__aenter__',old_server)
    class Model:
        def complete(self,*args,**kwargs):
            raise AssertionError('不可把不一致的工具能力送給模型')
    s=Settings()
    with pytest.raises(ModelError,match='重啟'):
        create_backend(s,client=Model()).answer(AnswerRequest('請更新P03進度',s.student_id,s.reference_time))
