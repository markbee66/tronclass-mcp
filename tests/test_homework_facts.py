from copy import deepcopy
import pytest
from tronclass.config import Settings
from tronclass.database import CourseRepository


def course_results():
    settings=Settings();repo=CourseRepository(settings.db_path)
    notices=repo.course_records(settings.student_id,None,'announcements')
    submitted={r['assignment_id']:r for r in repo.course_records(settings.student_id,None,'submissions')}
    records=[{**a,'submission_record':submitted.get(a['assignment_id']),
              'announcements':[n for n in notices if n['course_id']==a['course_id']]}
             for a in repo.course_records(settings.student_id,None,'assignments')]
    return [{'tool':'course_work','course_id':None,'records':records}]


def test_counts_are_deduplicated_and_overdue_uses_the_matching_effective_source():
    from tronclass.homework_facts import build_homework_facts
    rows=course_results(); before=deepcopy(rows)
    facts=build_homework_facts(rows+rows,Settings().reference_time)
    assert facts['counts']=={'total':14,'submitted':6,'unsubmitted':8,'unknown':0}
    items={r['assignment_id']:r for r in facts['assignments']}
    assert items['C04-R2']['deadline_status']=='overdue'
    assert items['C01-HW4']['deadline_status']=='unknown'
    assert items['C02-HW3']['deadline_source_id']=='A06'
    assert rows==before


def test_missing_submission_is_unknown_not_unsubmitted_or_incomplete():
    from tronclass.homework_facts import build_homework_facts
    facts=build_homework_facts([{'tool':'assignments','records':[{'course_id':'C01','assignment_id':'A','title':'作業一','due':None}]}],Settings().reference_time)
    assert facts['counts']['unknown']==1 and facts['counts']['unsubmitted']==0
    assert facts['assignments'][0]['submission_state']=='unknown'


def test_missing_year_is_not_guessed_from_the_computer_clock():
    from tronclass.homework_facts import build_homework_facts
    row={'course_id':'C01','assignment_id':'A','title':'作業一','due':None,
         'announcements':[{'announcement_id':'N','course_id':'C01','title':'作業一更正','posted_at':'2026-10-01 12:00','content':'作業一截止改為11/5 13:40。'}]}
    facts=build_homework_facts([{'tool':'course_work','records':[row]}],Settings().reference_time)
    assert facts['assignments'][0]['deadline_status']=='unknown'


def test_explicit_wrong_unsubmitted_count_is_a_program_finding():
    from tronclass.homework_facts import build_homework_facts, check_homework_counts
    facts=build_homework_facts(course_results(),Settings().reference_time)
    assert check_homework_counts('您有4項作業未繳。',facts)
    assert check_homework_counts('您有4項作業尚未完成（狀態為「未繳」）。',facts)
    assert not check_homework_counts('目前共有8項未繳作業。',facts)
    assert not check_homework_counts('建議今天先做2項未繳作業。',facts)
    assert not check_homework_counts('如果有4項未繳作業，可以分兩天做。',facts)
    assert not check_homework_counts('不是有4項未繳作業，而是有8項。',facts)


def test_course_specific_and_unknown_counts_are_not_compared_to_global_total():
    from tronclass.homework_facts import build_homework_facts, check_homework_counts
    facts=build_homework_facts(course_results(),Settings().reference_time)
    assert not check_homework_counts('統計學共有3項未繳作業。',facts,['統計學'])
    facts['counts']['unknown']=1
    assert not check_homework_counts('共有4項未繳作業。',facts)


def test_notice_date_after_assignment_clause_does_not_leak_other_assignment_dates():
    from tronclass.answer_check import notice_deadlines
    values=notice_deadlines('作業三改為紙本繳交，請於11/5上課開始時（13:40）交到講台。作業四截止為11/20 23:59。','作業三')
    assert values==[(None,11,5,(13,40))]


@pytest.mark.review_agent
def test_program_count_check_revises_even_when_model_reviewer_approves():
    from scripted_model import Scripted,approve,ask,plan
    model=Scripted([plan([{'tool':'course_work','course_id':None}])],[approve(),approve()],
                   ['目前共有4項未繳作業。','目前共有8項未繳作業。'])
    result=ask(model,'我要完成甚麼作業')
    assert result.answer=='目前共有8項未繳作業。'
    assert result.metadata['homework_facts']['counts']['unsubmitted']==8
    assert result.metadata['revisions']==1
    assert any('homework_facts' in m[0]['content'] for m in model.requests)


@pytest.mark.review_agent
def test_count_still_wrong_after_one_revision_is_blocked_with_program_total():
    from scripted_model import Scripted,approve,ask,plan
    model=Scripted([plan([{'tool':'course_work','course_id':None}])],[approve(),approve()],
                   ['目前共有4項未繳作業。','目前共有4項未繳作業。'])
    result=ask(model,'我要完成甚麼作業')
    assert result.metadata['route']=='evidence_blocked'
    assert '已確認未繳：8' in result.answer


def test_top_level_official_notices_are_used_and_date_only_does_not_invent_midnight():
    from tronclass.homework_facts import build_homework_facts
    records=course_results()[0]['records']
    row=next(x for x in records if x['assignment_id']=='C02-HW3')
    notices=row['announcements']
    raw={k:v for k,v in row.items() if k!='announcements'}
    result=build_homework_facts([{'tool':'assignments','records':[raw],'official_announcements':notices}],Settings().reference_time)
    assert result['assignments'][0]['deadline_source_id']=='A06'
    raw={**raw,'due':'2026-10-31','title':'作業十','assignment_id':'A'}
    result=build_homework_facts([{'tool':'assignments','records':[raw]}],Settings().reference_time)
    assert result['assignments'][0]['deadline_status']=='due_today_time_unknown'
    assert result['assignments'][0]['comparison_time'] is None
