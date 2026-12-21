import pytest
from scripted_model import Scripted, plan
from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend

pytestmark = pytest.mark.review_agent


def run(question, model, **kwargs):
    s = Settings(direct_course_queries=True)
    return create_backend(s, client=model).answer(AnswerRequest(question, s.student_id, s.reference_time, **kwargs))


@pytest.mark.parametrize('noun,tool', [('作業','assignments'), ('公告','announcements'), ('測驗','quizzes'),
                                       ('教材','learning_materials')])
def test_named_list_does_not_generate(noun, tool):
    result = run(f'資料結構有哪些{noun}？', Scripted())
    assert result.metadata['model_calls'] == 0
    assert result.tool_calls[-1]['tool'] == tool and result.tool_calls[-1]['course_id'] == 'C01'
    assert '資料結構' in result.answer
    assert result.focus['confirmed'] and result.focus['candidates'][0]['entity_id'] == 'C01'


def test_scoped_pending():
    result = run('資料結構有哪些作業沒交？', Scripted())
    assert '二元搜尋樹' in result.answer and '假設檢定' not in result.answer


def test_confirmed_followup_needs_no_model():
    initial = run('資料結構有哪些公告？', Scripted())
    result = run('那門課有哪些作業？', Scripted(),
                 history=[{'role':'user','content':'資料結構有哪些公告？'}], focus=initial.focus)
    assert result.metadata['model_calls'] == 0 and '二元搜尋樹' in result.answer


def test_verified_followup_uses_one_model_call():
    model = Scripted([plan([{'tool':'assignments','course_id':'C01'}])])
    result = run('那門課有哪些作業？', model,
                 history=[{'role':'user','content':'資料結構有幾學分？'}])
    assert model.kinds == ['plan']
    assert '二元搜尋樹' in result.answer


def test_review_timeout_isolated():
    from tronclass.llm import HttpModelClient
    from tronclass.review import reviewer_for
    client = HttpModelClient(Settings(timeout_seconds=600))
    assert reviewer_for(client).settings.timeout_seconds == 60
    assert client.settings.timeout_seconds == 600
    assert reviewer_for(HttpModelClient(Settings(timeout_seconds=9))).settings.timeout_seconds == 9


def test_followup_refuses_mismatched_model_scope():
    from tronclass.direct_query import verified_followup
    s = Settings()
    request = AnswerRequest('那門課有哪些作業？', s.student_id, s.reference_time,
                            history=[{'role':'user','content':'資料結構有幾學分？'}])
    courses = [{'course_id':'C01','name':'資料結構'}]
    focus = {'candidates':[{'type':'course','course_id':'C01','entity_id':'C01'}],'confirmed':True}
    for tool, cid in [('assignments','C02'), ('quizzes','C01'), ('assignments',None)]:
        assert not verified_followup(request, courses, focus, [{'tool':tool,'course_id':cid}])
        assert not verified_followup(request, courses, {}, [{'tool':tool,'course_id':cid}])
    assert not verified_followup(request, courses, {**focus, 'confirmed':False},
                                 [{'tool':'assignments','course_id':'C01'}])
