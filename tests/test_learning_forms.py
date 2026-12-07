from streamlit.testing.v1 import AppTest

from tronclass.config import ROOT, Settings
from tronclass.mcp_bridge import call_mcp


def button(app,label):
    return next(b for b in app.button if b.label==label)


def test_goal_progress_and_partial_plan_through_actual_forms():
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=25).run()
    app.text_input(key='goal_title_None').set_value('統計期末及格')
    button(app,'儲存學習目標').click().run()
    assert not app.exception and not app.error
    state,_=call_mcp(Settings(),'planning_state')
    assert state['goals'][0]['title']=='統計期末及格'
    app.selectbox(key='progress_task').select('P03').run()
    app.number_input(key='completed_P03').set_value(30)
    app.number_input(key='remaining_P03').set_value(45)
    button(app,'儲存進度').click().run()
    assert not app.exception and not app.error
    state,_=call_mcp(Settings(),'planning_state')
    task=next(t for t in state['tasks'] if t['task_id']=='P03')
    assert task['completed_minutes']==30 and task['remaining_minutes']==45
    assert task['status']=='in_progress'
    button(app,'產生任務排序').click().run()
    assert app.session_state['daily_plan']['plan']['total_minutes']==120


def test_course_import_form_requires_review_and_preserves_official_sources():
    app=AppTest.from_file(str(ROOT/'app.py'),default_timeout=25).run()
    next(w for w in app.checkbox if w.label=='顯示課程作業與公告').check().run()
    next(w for w in app.selectbox if w.label=='課程作業').select('C02-HW3').run()
    button(app,'登錄課程待辦').click().run()
    assert any('核對' in e.value for e in app.error)
    next(w for w in app.checkbox if w.label=='已核對最新公告的期限與繳交方式').check()
    from datetime import date, time
    next(w for w in app.date_input if w.label=='核對公告後的截止日期').set_value(date(2026,11,5))
    next(w for w in app.time_input if w.label=='核對公告後的截止時刻').set_value(time(13,40))
    button(app,'登錄課程待辦').click().run()
    assert not app.exception and not app.error
    state,_=call_mcp(Settings(),'planning_state')
    item=next(t for t in state['tasks'] if t.get('assignment_id')=='C02-HW3')
    assert item['deadline']=='2026-11-05T13:40:00+08:00'
    assert any(n['announcement_id']=='A06' for n in item['course_evidence']['announcements'])
