"""Timing breakdown, real progress stages, and the measured choice between sequential and concurrent queries."""
import csv
import json

import pytest

from tronclass.config import ROOT, Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError

KEEP = {'candidates': [], 'confirmed': False}
WRITE_AND_QUERY = {'calls': [{'tool': 'announcements', 'course_id': 'C01'}, {'tool': 'assignments', 'course_id': 'C01'}],
                   'actions': [{'tool': 'update_task_progress', 'arguments': {
                       'task_id': 'P01', 'completed_minutes': 30, 'remaining_minutes': None, 'progress_note': None}}]}
QUESTION = '請幫我更新整理小組報告資料的進度，已做30分鐘，再告訴我資料結構作業三的公告'


class Model:
    def __init__(self, plan, fail_at=None):
        self.plan, self.fail_at = plan, fail_at

    def complete(self, messages, *, response_schema=None):
        stage = 'planning' if response_schema else 'answering'
        if stage == self.fail_at:
            raise ModelError('模擬的模型連線失敗。')
        if response_schema:
            return Completion(json.dumps({'reply': '', 'focus_action': 'clear', 'focus': KEEP, **self.plan},
                                         ensure_ascii=False), 'fixture', {})
        return Completion('依資料回答。', 'fixture', {})


def ask(model, question, progress=None, name='assistant'):
    settings = Settings(model='fixture')
    backend = create_backend(settings, name, client=model)
    request = AnswerRequest(question, settings.student_id, settings.reference_time)
    return backend.answer(request, progress=progress) if progress else backend.answer(request)


def test_timing_splits_tool_time_by_role_and_keeps_the_original_fields():
    result = ask(Model(WRITE_AND_QUERY), QUESTION)
    timing, steps = result.metadata['timing'], result.metadata['collaboration']
    assert {'preparation_seconds', 'model_request_seconds', 'total_seconds'} <= timing.keys()
    tool_steps = [step for step in steps if step['tool']]
    assert timing['tool_seconds'] == [{'role': s['role'], 'tool': s['tool'], 'seconds': s['seconds']} for s in tool_steps]
    for key, role in (('context_tools_seconds', 'context'), ('query_tools_seconds', 'retriever'),
                      ('write_seconds', 'writer')):
        assert timing[key] == pytest.approx(sum(s['seconds'] for s in tool_steps if s['role'] == role), abs=1e-3)
    assert timing['total_seconds'] >= timing['model_request_seconds']


def test_roles_that_did_not_run_have_unknown_time_not_zero():
    timing = ask(Model({'calls': [], 'reply': '你好，有什麼需要幫忙？'}), '你可以做什麼？').metadata['timing']
    assert timing['query_tools_seconds'] is None and timing['write_seconds'] is None
    assert timing['context_tools_seconds'] is not None


def test_progress_reports_the_real_stages_in_order():
    events = []
    ask(Model(WRITE_AND_QUERY), QUESTION, events.append)
    assert [(e['stage'], e['state']) for e in events] == [
        ('context', 'start'), ('context', 'done'), ('planning', 'start'), ('planning', 'done'),
        ('reviewing', 'start'), ('reviewing', 'done'),
        ('saving', 'start'), ('saving', 'done'), ('tools', 'start'), ('tools', 'done'),
        ('answering', 'start'), ('answering', 'done'), ('reviewing', 'start'), ('reviewing', 'done')]
    assert next(e for e in events if e['stage'] == 'tools')['tools'] == ['announcements', 'assignments']
    elapsed = [e['elapsed'] for e in events]
    assert elapsed == sorted(elapsed)


@pytest.mark.parametrize('fail_at', ['planning', 'answering'])
def test_progress_names_the_stage_that_failed(fail_at):
    events = []
    with pytest.raises(ModelError):
        ask(Model({'calls': [{'tool': 'announcements', 'course_id': 'C01'}]}, fail_at), '資料結構有什麼公告？',
            events.append)
    assert (events[-1]['stage'], events[-1]['state']) == (fail_at, 'failed')
    assert events[-1]['error'] == '模擬的模型連線失敗。'


def test_system1_reports_progress_without_changing_what_it_sends():
    sent = []

    class Recording:
        def complete(self, messages):
            sent.append(messages)
            return Completion('回答', 'fixture', {})

    events = []
    ask(Recording(), '資料結構作業三何時截止？', name='system1')
    ask(Recording(), '資料結構作業三何時截止？', events.append, name='system1')
    assert sent[0] == sent[1]
    assert [(e['stage'], e['state']) for e in events] == [
        ('context', 'start'), ('context', 'done'), ('answering', 'start'), ('answering', 'done')]
    greeting = []
    ask(Recording(), '你好', greeting.append, name='system1')
    assert [(e['stage'], e['state']) for e in greeting] == [(e['stage'], e['state']) for e in events]
    assert len(sent) == 3


def test_chat_shows_the_failed_stage_instead_of_a_fixed_wait_estimate(monkeypatch):
    from streamlit.testing.v1 import AppTest
    import tronclass.llm
    monkeypatch.setenv('OLLAMA_MODEL', 'fixture')
    monkeypatch.setattr(tronclass.llm, 'create_model_client',
                        lambda *a, **kw: Model({'calls': []}, fail_at='planning'))
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=25).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    app.chat_input[0].set_value('資料結構的公告有哪些重點需要注意？').run()
    assert not app.exception
    status = app.status[0]
    assert status.state == 'error' and '模型規劃' in status.label and '失敗' in status.label
    assert any('模擬的模型連線失敗' in item.value for item in app.error)
    assert not any('模擬的模型連線失敗' in item.value for item in app.markdown)
    assert '10–20 秒' not in (ROOT / 'app.py').read_text(encoding='utf-8')
    app.run()
    assert not app.exception
    assert any(item.label == '近期失敗診斷' for item in app.expander)


def test_evaluation_csv_has_tool_timing_columns(tmp_path):
    from evaluation.run import run_cases
    settings = Settings(model='fixture')
    output = tmp_path / 'timing.jsonl'
    backend = create_backend(settings, client=Model(WRITE_AND_QUERY))
    assert run_cases(backend, settings, [{'id': 'write', 'question': QUESTION}], 1, output) == 0
    system1 = create_backend(settings, 'system1', client=Model({}))
    assert run_cases(system1, settings, [{'id': 's1', 'question': '作業三何時截止？'}], 1, tmp_path / 's1.jsonl') == 0
    with output.with_suffix('.csv').open(encoding='utf-8-sig', newline='') as stream:
        row = next(csv.DictReader(stream))
    assert float(row['context_tools_seconds']) >= 0 and float(row['query_tools_seconds']) >= 0
    assert float(row['write_seconds']) >= 0
    with (tmp_path / 's1.csv').open(encoding='utf-8-sig', newline='') as stream:
        row = next(csv.DictReader(stream))
    assert row['context_tools_seconds'] == row['query_tools_seconds'] == row['write_seconds'] == ''


def test_concurrent_and_sequential_queries_return_the_same_results(capsys):
    from evaluation.latency import main, measure_tools
    rows = measure_tools(Settings(), repeat=2)
    assert {row['set'] for row in rows} == {'preparation', 'cross_course'}
    for row in rows:
        assert row['identical'] is True and row['runs'] == 2
        assert row['decision'] in {'sequential', 'concurrent'}
        assert row['decision'] == ('concurrent' if row['saving_ms'] >= 50 else 'sequential')
    assert main(['--tools', '--repeat', '1']) == 0
    printed = [json.loads(line) for line in capsys.readouterr().out.splitlines()]
    assert {row['set'] for row in printed} == {'preparation', 'cross_course'}
    assert all('C:' not in json.dumps(row) for row in printed)


def test_extra_date_on_read_only_homework_is_not_sent_to_mcp():
    calls = [{'tool': 'course_work', 'course_id': 'C01', 'date': '2026-10-31'},
             {'tool': 'course_work', 'course_id': 'C01'},
             {'tool': 'availability', 'course_id': None, 'date': '2026-10-31'}]
    result = ask(Model({'calls': calls}), '資料結構今天有什麼作業？我今天有空嗎？')
    assert result.tool_calls == calls[1:]
    assert result.metadata['execution_context']['ignored_tool_dates'] == [calls[0]]


def test_bad_plan_never_shows_success_before_failure():
    events = []
    with pytest.raises(ModelError, match='YYYY-MM-DD'):
        ask(Model({'calls': [{'tool': 'course_work', 'course_id': None, 'date': '2026-02-30'}]}),
            '有哪些作業？', events.append)
    assert [e['state'] for e in events if e['stage'] == 'planning'] == ['start', 'failed']


def test_extra_date_cannot_enable_writes():
    with pytest.raises(ModelError, match='不接受日期'):
        ask(Model({**WRITE_AND_QUERY, 'calls': [dict(WRITE_AND_QUERY['calls'][0], date='2026-10-31')]}), QUESTION)
