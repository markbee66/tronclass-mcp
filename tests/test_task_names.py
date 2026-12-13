"""Task names are usable without asking people to copy internal identifiers."""
import json

import pytest

from tronclass.config import ROOT, Settings
from tronclass.contracts import AnswerRequest
from tronclass.conversations import ConversationRepository, ConversationConflict
from tronclass.factory import create_backend
from tronclass.learning_actions import saved_update_receipt, validate_task_targets
from tronclass.llm import Completion, ModelError
from tronclass.planning import PlannerRepository, build_plan, planner_path
from tronclass.plan_response import render_plan


def duplicates():
    repo = PlannerRepository(planner_path(), Settings().student_id)
    records = []
    for remaining, note in ((90, '還有最後三題'), (60, '還有最後兩題')):
        item = repo.add_task('測試統計練習', 120, 2, None, 'personal', [])
        records.append(repo.update_task(item['task_id'], {
            'completed_minutes':30, 'remaining_minutes':remaining, 'progress_note':note}))
    return repo, records


def test_same_name_labels_distinguish_progress_without_internal_identifiers():
    from tronclass.task_presentation import task_labels
    repo, records = duplicates()
    labels = task_labels(repo.state()['tasks'])
    assert labels['P01'] == '整理小組報告資料'
    assert labels[records[0]['task_id']] != labels[records[1]['task_id']]
    assert '90' in labels[records[0]['task_id']] and '最後三題' in labels[records[0]['task_id']]
    assert '60' in labels[records[1]['task_id']] and '最後兩題' in labels[records[1]['task_id']]
    assert all(task_id not in label for task_id, label in labels.items())
    identical = [dict(records[0], task_id='internal-a'), dict(records[0], task_id='internal-b')]
    assert len(set(task_labels(identical).values())) == 2


def test_plan_defaults_to_names_and_retains_identifier_detail_on_request():
    repo, records = duplicates()
    state = repo.state()
    plan = build_plan(state['tasks'], state['availability'], '2026-10-31', Settings().reference_time, 60)
    answer = render_plan(plan)
    for item in state['tasks']:
        assert item['title'] in answer
        assert item['task_id'] not in answer
    details = render_plan(plan, show_identifiers=True)
    assert all(item['task_id'] in details for item in state['tasks'])
    assert '還有最後兩題' in answer and '還有最後三題' in answer


def test_saved_receipt_uses_names_for_dependencies_and_keeps_ids_in_metadata_only():
    repo, records = duplicates()
    item = dict(records[1], dependencies=['P01'])
    answer = saved_update_receipt([item], tasks=repo.state()['tasks'])
    assert item['task_id'] not in answer
    assert 'P01' not in answer and '整理小組報告資料' in answer
    assert '進行中' in answer and 'personal' not in answer
    assert item['task_id'] in saved_update_receipt([item], tasks=repo.state()['tasks'], show_identifiers=True)


def test_ambiguous_update_offers_human_choice_and_does_not_require_copying_uuid():
    repo, records = duplicates()
    action = {'tool':'update_task_progress', 'arguments':dict(task_id=records[0]['task_id'],
        completed_minutes=None, remaining_minutes=50, progress_note=None)}
    with pytest.raises(ModelError) as caught:
        validate_task_targets([action], repo.state(), {'candidates':[], 'confirmed':False}, '請更新測試統計練習')
    message = str(caught.value)
    assert '選擇目前任務' in message and '最後三題' in message and '最後兩題' in message
    assert all(item['task_id'] not in message for item in records)


def test_chosen_task_focus_is_room_scoped_persistent_and_conflict_checked(tmp_path):
    repo = ConversationRepository(tmp_path/'chats.db', 'source', 'student')
    room = repo.create()
    focus = {'candidates':[{'type':'task','course_id':None,'entity_id':'internal'}], 'confirmed':True}
    repo.set_focus(room['id'], room['revision'], focus)
    reopened = ConversationRepository(tmp_path/'chats.db', 'source', 'student')
    assert reopened.load(room['id'])['focus'] == focus
    assert reopened.load(room['id'])['messages'] == []
    assert not reopened.create()['focus']
    with pytest.raises(ConversationConflict):
        repo.set_focus(room['id'], room['revision'], {'candidates':[], 'confirmed':False})
    assert reopened.load(room['id'])['focus'] == focus


def test_direct_recall_receives_actual_preparation_trace_and_name_guidance():
    settings = Settings()
    seen = []
    class Model:
        def complete(self, messages, *, response_schema=None):
            seen.append(messages)
            system = messages[0]['content']
            context = json.loads(system.split('<execution_context>\n')[1].split('\n</execution_context>')[0])
            assert {'courses','assignments','personal_tasks'} <= set(context['preparation_tools'])
            assert '不代表完全沒有呼叫工具' in system
            assert '以任務名稱' in system
            assert response_schema['properties']['show_identifiers']['type'] == 'boolean'
            return Completion(json.dumps({'calls':[], 'reply':'剛才預計整理資料45分鐘。'}), 'fixture', {})
    result = create_backend(settings, client=Model()).answer(AnswerRequest('你剛剛排了什麼？',
        settings.student_id, settings.reference_time, history=[{'role':'assistant','content':'預計整理資料45分鐘。'}]))
    assert len(seen) == 1 and result.tool_calls == [] and result.metadata['updates'] == []


def test_plan_priority_evidence_distinguishes_waiting_deadlines_and_recorded_status():
    from tronclass.planning import TASK_FIELD_SEMANTICS
    repo, _ = duplicates()
    state = repo.state()
    plan = build_plan(state['tasks'], state['availability'], '2026-10-31', Settings().reference_time, 60)
    first = plan['scheduled'][0]
    waiting = next(t for t in plan['unscheduled'] if t['task_id'] == 'P04')
    assert waiting['deadline'] < first['deadline']
    assert '可執行任務' in first['reason'] and '等待' in plan['ordering_scope']
    assert '不能證明從未開始' in TASK_FIELD_SEMANTICS['status']['description']


@pytest.mark.parametrize('show_identifiers', [False, True])
def test_model_presentation_flag_controls_receipt_without_changing_saved_actions(show_identifiers):
    settings = Settings()
    class Model:
        def complete(self, messages, *, response_schema=None):
            return Completion(json.dumps({'calls':[], 'reply':'', 'show_identifiers':show_identifiers,
                'actions':[{'tool':'add_personal_task','arguments':dict(title='閱讀筆記',estimated_minutes=20,
                 importance=2,deadline=None,source='personal',dependencies=[],course_id=None,goal_ids=[])}]}), 'fixture', {})
    question = '請新增閱讀筆記，預估20分鐘' + ('，並列出完整任務編號' if show_identifiers else '')
    result = create_backend(settings, client=Model()).answer(AnswerRequest(question,settings.student_id,settings.reference_time))
    task_id = result.metadata['updates'][0]['task_id']
    assert (task_id in result.answer) is show_identifiers
    assert result.focus['candidates'][0]['entity_id'] == task_id
    assert result.metadata['model_calls'] == 2  # planner and its reviewer; no answering request


def test_invalid_presentation_option_rejects_before_any_data_is_saved():
    settings = Settings()
    repo, tasks = duplicates()
    before = repo.state()
    class Model:
        def complete(self, messages, *, response_schema=None):
            return Completion(json.dumps({'calls':[], 'reply':'', 'show_identifiers':'false',
                'actions':[{'tool':'set_task_status','arguments':{'task_id':tasks[0]['task_id'],'status':'done'}}]}), 'fixture', {})
    with pytest.raises(ModelError, match='顯示選項'):
        create_backend(settings, client=Model()).answer(AnswerRequest(
            '請將測試統計練習標記完成', settings.student_id, settings.reference_time))
    assert repo.state() == before


def test_chat_picker_selects_exact_duplicate_persists_and_supports_this_task_update(monkeypatch):
    from streamlit.testing.v1 import AppTest
    import tronclass.llm
    repo, tasks = duplicates()
    before = repo.state()
    requests = []
    class Model:
        def complete(self, messages, *, response_schema=None):
            requests.append(messages)
            previous = json.loads(messages[0]['content'].split('<previous_focus>\n')[1].split('\n</previous_focus>')[0])
            assert previous['confirmed'] and previous['candidates'][0]['entity_id'] == tasks[1]['task_id']
            return Completion(json.dumps({'calls':[], 'reply':'', 'actions':[
                {'tool':'update_task_progress','arguments':dict(task_id=tasks[1]['task_id'],completed_minutes=None,
                    remaining_minutes=50,progress_note=None)}]}), 'fixture', {})
    monkeypatch.setenv('OLLAMA_MODEL','fixture')
    monkeypatch.setattr(tronclass.llm,'create_model_client',lambda *a,**kw:Model())
    app = AppTest.from_file(str(ROOT/'app.py'),default_timeout=25).run()
    app.selectbox(key='ollama_mode').select('本機 Ollama').run()
    room_id = app.session_state['chat_room']
    picker_key = 'chat_task_choice_' + room_id
    options = app.selectbox(key=picker_key).options
    assert any('最後三題' in option for option in options)
    assert any('最後兩題' in option for option in options)
    assert not any(task['task_id'] in option for task in tasks for option in options)
    app.selectbox(key=picker_key).select(tasks[1]['task_id']).run()
    assert not app.session_state['dialogue_focus'].get('confirmed')
    app.button(key='confirm_chat_task_' + room_id).click().run()
    assert not app.exception and not app.error and not requests
    assert repo.state() == before
    reopened = AppTest.from_file(str(ROOT/'app.py'),default_timeout=25).run()
    reopened.selectbox(key='ollama_mode').select('本機 Ollama').run()
    assert reopened.session_state['dialogue_focus']['candidates'][0]['entity_id'] == tasks[1]['task_id']
    reopened.chat_input[0].set_value('請把這件任務的預估剩餘工時改為50分鐘').run()
    assert not reopened.exception and not reopened.error
    current = {t['task_id']:t for t in repo.state()['tasks']}
    assert current[tasks[0]['task_id']]['remaining_minutes'] == 90
    assert current[tasks[1]['task_id']]['remaining_minutes'] == 50
    assert len(requests) == 1
    assert tasks[1]['task_id'] not in reopened.session_state['messages'][-1]['content']
