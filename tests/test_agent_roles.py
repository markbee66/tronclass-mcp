"""Roles, their tool permissions and the trace each answer keeps."""
import asyncio

import pytest

from tronclass.agents import ORDER, ROLES, RoleGateway, Trace, allowed
from tronclass.config import Settings
from tronclass.llm import ModelError
from tronclass.mcp_bridge import McpGateway


def with_gateway(body):
    async def run():
        async with McpGateway(Settings()) as gateway:
            return await body(gateway)
    return asyncio.run(run())


def test_roles_follow_the_fixed_order_and_only_program_roles_hold_tools():
    assert ORDER == ('context', 'planner', 'write_guard', 'writer', 'retriever', 'answerer', 'renderer')
    assert set(ROLES) == set(ORDER)
    assert {name for name, role in ROLES.items() if role.kind == 'model'} == {'planner', 'answerer'}
    assert all(not role.tools for role in ROLES.values() if role.kind == 'model')


def test_retriever_may_use_only_tools_the_server_marks_read_only():
    async def body(gateway):
        tools = gateway.tools
        assert allowed('retriever', 'task_plan', tools) and allowed('retriever', 'announcements', tools)
        assert not allowed('retriever', 'apply_learning_updates', tools)
        assert not allowed('retriever', 'import_course_task', tools)
        assert allowed('writer', 'apply_learning_updates', tools) and not allowed('writer', 'task_plan', tools)
        assert not allowed('planner', 'courses', tools) and not allowed('answerer', 'courses', tools)
    with_gateway(body)


def test_denied_calls_never_reach_the_server_and_are_traced():
    async def body(gateway):
        trace = Trace()
        retriever = RoleGateway(gateway, 'retriever', trace)
        with pytest.raises(ModelError, match='retriever'):
            await retriever.call('apply_learning_updates', {'updates': [], 'expected_revision': 'x', 'mutation_id': 'y'})
        data = await retriever.call('announcements', {'course_id': 'C01'})
        return trace, data, list(gateway.executed_tools)
    trace, data, executed = with_gateway(body)
    assert executed == ['announcements']
    denied, ok = trace.steps
    assert (denied['role'], denied['tool'], denied['decision'], denied['outcome']) == (
        'retriever', 'apply_learning_updates', 'denied', 'not_run')
    assert (ok['decision'], ok['outcome'], ok['summary']['records']) == ('allowed', 'succeeded', len(data['records']))
    assert ok['summary']['input'] == {'course_id': 'C01'} and len(ok['summary']['sha256']) == 64


def test_failed_tool_calls_are_traced_as_failed():
    async def body(gateway):
        trace = Trace()
        with pytest.raises(ModelError):
            await RoleGateway(gateway, 'retriever', trace).call('task_plan', {'course_id': None, 'date': 'not-a-date'})
        return trace
    step = with_gateway(body).steps[0]
    assert (step['decision'], step['outcome']) == ('allowed', 'failed') and step['summary']['error']


def test_each_answer_shows_its_collaboration_log_and_exports_it(monkeypatch):
    import json
    from streamlit.testing.v1 import AppTest
    import tronclass.llm
    from tronclass.config import ROOT
    from tronclass.llm import Completion

    class Model:
        def complete(self, messages, *, response_schema=None):
            if response_schema:
                return Completion(json.dumps({'calls': [{'tool': 'announcements', 'course_id': 'C01'}], 'reply': '',
                                              'focus_action': 'clear', 'focus': {'candidates': [], 'confirmed': False}}),
                                  'fixture', {})
            return Completion('依公告回答。', 'fixture', {})

    monkeypatch.setenv('OLLAMA_MODEL', 'fixture')
    monkeypatch.setattr(tronclass.llm, 'create_model_client', lambda *a, **kw: Model())
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=25).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    app.chat_input[0].set_value('資料結構有什麼公告？').run()
    assert not app.exception and not app.error
    assert any(item.value == '**協作紀錄**' for item in app.markdown)
    table = next(frame.value for frame in app.dataframe if '角色' in frame.value.columns)
    assert list(table['角色']) == ['context', 'context', 'context', 'planner', 'retriever', 'answerer']
    exported = app.session_state['records'][-1]['result']['metadata']['collaboration']
    assert [step['role'] for step in exported] == list(table['角色'])


def test_trace_rejects_steps_out_of_order():
    trace = Trace()
    trace.record('context', 'read')
    trace.record('planner', 'plan')
    with pytest.raises(RuntimeError):
        trace.record('context', 'read')
    trace.record('answerer', 'answer')
    trace.record('renderer', 'receipt')  # the receipt is placed around the answer
