"""Simple lookups save reviewer requests; uncertainty restores independent review."""
import pytest

from scripted_model import Scripted, approve, ask, decisions, plan, truncated

pytestmark = pytest.mark.review_agent


@pytest.mark.parametrize('history', [[], [{'role': 'user', 'content': '你好'}]])
def test_greeting_rejects_false_recall_even_after_approval(history):
    model = Scripted([plan(recall_plan_ref=0), plan(reply='早安！今天想聊什麼？')], [approve()])
    result = ask(model, '早安', history=history)
    assert result.answer == '早安！今天想聊什麼？'
    assert not result.metadata['recall']


def test_repeated_greeting_recall_cannot_display_a_plan():
    model = Scripted([plan(recall_plan_ref=0), plan(recall_plan_ref=1)], [approve()])
    result = ask(model, '早安')
    assert '已攔截' in result.answer
    assert not result.metadata['recall']
    assert model.kinds == ['plan', 'review', 'plan']

CLASSROOM = plan([{'tool': 'courses', 'course_id': 'C01'}])
QUESTION = '資料結構的教室在哪裡？'


@pytest.mark.parametrize('provider', ['ollama', 'cloudflare', 'cloudflare_workers'])
def test_simple_lookup_uses_two_requests_and_reports_program_checks_only(provider):
    from tronclass.config import Settings
    from tronclass.contracts import AnswerRequest
    from tronclass.factory import create_backend

    settings = Settings(provider=provider)
    model = Scripted([CLASSROOM], answers=['資料結構的教室請參考課程紀錄。'])
    result = create_backend(settings, client=model).answer(
        AnswerRequest(QUESTION, settings.student_id, settings.reference_time))
    assert model.kinds == ['plan', 'answer']
    assert result.metadata['model_calls'] == 2
    assert result.metadata['review_policy']['plan']['required'] is False
    assert result.metadata['review_policy']['answer']['required'] is False
    assert decisions(result, 'planner') == [(1, 'accepted_without_review')]
    assert decisions(result, 'answerer') == [(1, 'accepted_without_review')]
    assert result.verification == '規劃：簡單查詢，僅經程式核對；回答：簡單查詢，僅經程式核對'
    assert '查核代理未完成' not in result.answer
    assert [s['stage'] for s in result.metadata['stages']] == ['planning', 'answering']
    assert {'plan_checker', 'answer_checker'} <= {s['role'] for s in result.metadata['collaboration']}


@pytest.mark.parametrize('question,call,history', [
    ('請比較資料結構和統計學的教室', {'tool': 'courses', 'course_id': None}, []),
    ('那教室呢？', {'tool': 'courses', 'course_id': 'C01'}, [{'role': 'user', 'content': '資料結構在哪上課？'}]),
    (QUESTION, {'tool': 'courses', 'course_id': 'C02'}, []),
    (QUESTION, {'tool': 'grade_overview', 'course_id': 'C01'}, []),
    ('資料結構的教室在哪裡？順便幫我排今天的計畫', {'tool': 'courses', 'course_id': 'C01'}, []),
    ('請計算資料結構加權成績', {'tool': 'grade_overview', 'course_id': 'C01'}, []),
])
def test_complex_unknown_or_mismatched_requests_keep_both_reviews(question, call, history):
    model = Scripted([plan([call])], [approve(), approve()], ['請依本輪紀錄查看資料。'])
    result = ask(model, question, history=history)
    assert model.kinds == ['plan', 'review', 'answer', 'review']
    assert result.metadata['review_policy']['plan']['required'] is True
    assert result.metadata['review_policy']['answer']['required'] is True


def test_program_finding_restores_answer_review_and_one_revision():
    model = Scripted([plan([{'tool': 'assignments', 'course_id': 'C01'}])], [approve()],
                     ['資料結構作業三截止時間是 11/13 23:59。', '資料結構有作業三：二元搜尋樹。'])
    result = ask(model, '資料結構有哪些作業？')
    assert model.kinds == ['plan', 'answer', 'review', 'answer']
    assert result.metadata['review_policy']['answer']['reason'] == 'program_findings'
    assert result.metadata['revisions'] == 1
    assert '11/13' not in result.answer


def test_corrected_deadline_restores_answer_review_without_repeating_planning():
    calls = [{'tool': tool, 'course_id': 'C01'} for tool in ('assignments', 'announcements')]
    model = Scripted([plan(calls)], [approve()], ['資料結構作業三截止時間為 11/13 中午 12:00（依 A04 更正）。'])
    result = ask(model, '資料結構作業三什麼時候截止？')
    assert model.kinds == ['plan', 'answer', 'review']
    assert result.metadata['review_policy']['answer']['reason'] == 'updated_evidence'


def test_truncated_simple_answer_is_never_reviewed_or_retried():
    model = Scripted([CLASSROOM], answers=[truncated('資料結構的教室')])
    result = ask(model, QUESTION)
    assert model.kinds == ['plan', 'answer']
    assert decisions(result, 'answerer') == [(1, 'incomplete')]
    assert '回答：輸出未完成' in result.verification


def test_self_contained_lookup_in_an_existing_chat_can_still_skip_reviews():
    model = Scripted([CLASSROOM], answers=['請參考資料結構的教室紀錄。'])
    result = ask(model, QUESTION, history=[{'role': 'user', 'content': '我想查統計學的資料。'}])
    assert model.kinds == ['plan', 'answer']
    assert result.metadata['review_policy']['plan']['required'] is False


@pytest.mark.parametrize('question,tools', [
    ('我有哪些課程？', [('courses', None)]),
    ('請列出資料結構作業清單', [('assignments', 'C01')]),
    ('資料結構的授課老師是誰？', [('course_instructors', 'C01')]),
    ('資料結構的助教是誰？', [('courses', 'C01')]),
    ('請問資料結構在哪裡上課？', [('courses', 'C01')]),
    ('資料結構幾點上課？', [('courses', 'C01')]),
    ('資料結構作業三什麼時候截止？', [('assignments', 'C01'), ('announcements', 'C01')]),
])
def test_lookup_templates_require_matching_tools_and_scope(question, tools):
    from tronclass.review_policy import plan_review_policy
    calls = [{'tool': tool, 'course_id': scope} for tool, scope in tools]
    courses = [{'name': '資料結構', 'course_id': 'C01'}]
    assert not plan_review_policy(question, courses, calls)['required']
    assert plan_review_policy(question + '並計算成績', courses, calls)['required']
    assert plan_review_policy(question, courses, calls, writing=True)['required']
    assert plan_review_policy(question, courses, calls, actions=[{'tool': 'update_task_progress'}])['required']
    assert plan_review_policy(question, courses, calls, findings=[{'code': 'test'}])['required']


def test_deadline_lookup_without_official_announcements_keeps_review():
    from tronclass.review_policy import plan_review_policy
    result = plan_review_policy('資料結構作業三什麼時候截止？', [{'name': '資料結構', 'course_id': 'C01'}],
                                [{'tool': 'assignments', 'course_id': 'C01'}])
    assert result == {'required': True, 'reason': 'plan_scope_or_tools'}


def test_deadline_lookup_without_a_named_assignment_keeps_review():
    from tronclass.review_policy import plan_review_policy
    result = plan_review_policy('資料結構什麼時候截止？', [{'name': '資料結構', 'course_id': 'C01'}],
                                [{'tool': tool, 'course_id': 'C01'} for tool in ('assignments', 'announcements')])
    assert result['required'] is True


def test_duplicate_course_names_are_never_treated_as_unambiguous_lookups():
    from tronclass.review_policy import plan_review_policy
    result = plan_review_policy(QUESTION, [{'name': '資料結構', 'course_id': course} for course in ('C01', 'C02')],
                                [{'tool': 'courses', 'course_id': 'C01'}])
    assert result == {'required': True, 'reason': 'ambiguous_course'}


def test_unqueried_facts_go_directly_to_revision_without_duplicate_model_review():
    calls = [{'tool': tool, 'course_id': 'C01'} for tool in ('assignments', 'announcements')]
    model = Scripted([plan(reply='資料結構作業三在11/13截止。'), plan(calls)],
                     [approve()], ['資料結構作業三截止時間為11/13中午12:00。'])
    result = ask(model, '早安', history=[{'role':'user', 'content':'資料結構作業三何時截止？'}])
    assert model.kinds == ['plan', 'plan', 'answer', 'review']
    assert result.metadata['review_policy']['plan'] == {'required':False, 'reason':'program_rejection'}
    assert result.metadata['review_policy']['answer']['required'] is True
    assert result.metadata['revisions'] == 1
    assert not decisions(result, 'plan_reviewer')
    assert result.metadata['route'] == 'tools'


def test_opening_greeting_keeps_model_generated_reminders():
    model = Scripted([plan([{'tool':'assignments', 'course_id':'C01'}])],
                     [approve(), approve()], ['早安！可以查看資料結構作業清單。'])
    result = ask(model, '早安')
    assert result.answer.startswith('早安！')
    assert model.kinds == ['plan', 'review', 'answer', 'review']
    assert result.metadata['model_called'] is True
