import asyncio

from tronclass.config import Settings
from tronclass.mcp_bridge import McpGateway


def test_real_stdio_progress_goal_partial_schedule_and_isolation():
    async def run():
        async with McpGateway(Settings(),in_process=False) as gateway:
            state=await gateway.call('planning_state',{})
            for task in state['tasks']:
                await gateway.call('set_task_status',{'task_id':task['task_id'],'status':'done'})
            for slot in state['availability']:
                await gateway.call('remove_availability',{'slot_id':slot['slot_id']})
            await gateway.call('add_availability',{'start_at':'2026-10-31T18:00:00+08:00','end_at':'2026-10-31T19:00:00+08:00'})
            goal=await gateway.call('save_learning_goal',{'title':'本週讀書目標','priority':3})
            item=await gateway.call('add_personal_task',dict(title='閱讀教材',estimated_minutes=120,importance=2,deadline=None,source='personal',dependencies=[]))
            await gateway.call('update_personal_task',{'task_id':item['task_id'],'changes':{
                'completed_minutes':30,'remaining_minutes':90,'goal_ids':[goal['goal_id']]}})
            plan=await gateway.call('task_plan',{'date':'2026-10-31','time_budget_minutes':60})
            assert plan['total_minutes']==60
            assert plan['scheduled'][0]['remaining_after_plan']==30
            assert '本週讀書目標' in plan['scheduled'][0]['reason']
            state=await gateway.call('planning_state',{})
            item=next(t for t in state['tasks'] if t['task_id']==item['task_id'])
            assert item['remaining_minutes']==90 and item['status']=='in_progress'
            assert gateway.metadata()['transport']=='stdio'
    asyncio.run(run())
