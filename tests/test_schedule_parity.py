"""The chat answer and the planner tab show one plan with the same rows, risks, legend and basis."""
from streamlit.testing.v1 import AppTest

from tronclass.config import ROOT, Settings
from tronclass.mcp_bridge import call_mcp
from tronclass.plan_response import plan_view, render_plan
from tronclass.workload import task_capacity, task_risks


def sample_plan():
    return call_mcp(Settings(), 'task_plan', {'course_id': None, 'date': '2026-10-31', 'time_budget_minutes': 120})[0]


def test_plans_carry_the_same_capacity_check_as_the_workload_analysis():
    plan = sample_plan()
    state = call_mcp(Settings(), 'planning_state')[0]
    capacity = task_capacity(state['tasks'], state['availability'], Settings().reference_time)
    assert plan['capacity'] == capacity
    assert {key: row['risk'] for key, row in capacity.items()} == task_risks(
        state['tasks'], state['availability'], Settings().reference_time)
    assert capacity['P03']['risk'] == 'at_risk' and capacity['P03']['shortfall_minutes'] == 30
    assert capacity['P04']['risk'] == 'waiting' and capacity['P01']['risk'] == 'ok'
    assert 'capacity' in plan['field_semantics']


def test_rows_merge_schedule_and_capacity_risk_and_the_legend_names_predictions():
    view = plan_view(sample_plan())
    rows = {row['任務']: row for row in view['scheduled']}
    assert '缺 30 分鐘' in rows['完成資料結構練習']['風險']
    assert rows['整理小組報告資料']['風險'] == '無'
    later = {row['任務']: row for row in view['unscheduled']}
    assert '缺 120 分鐘' in later['複習統計學筆記']['風險']
    assert later['等待組員回傳訪談紀錄']['風險'] == '無'
    assert any(w.startswith('完成資料結構練習：') for w in view['warnings'])
    kinds = {row['性質']: row['欄位'] for row in view['legend']}
    assert '預計投入' in kinds['預測'] and '已保存剩餘估計' in kinds['已保存資料'] and '風險' in kinds['分析']


def test_a_plan_saved_before_capacity_existed_still_renders():
    plan = sample_plan()
    del plan['capacity']
    view = plan_view(plan)
    assert [row['風險'] for row in view['scheduled']] == ['無', '無']
    assert all(row['風險'] == '無' for row in view['unscheduled'])


def frames(app):
    return [frame.value.to_dict('records') for frame in app.dataframe]


def test_chat_answer_and_planner_tab_show_the_same_plan():
    plan = sample_plan()
    view = plan_view(plan)
    chat = render_plan(plan)
    app = AppTest.from_file(str(ROOT / 'app.py'), default_timeout=25).run()
    next(item for item in app.button if item.label == '產生任務排序').click().run()
    assert not app.exception and not app.error
    assert app.session_state['daily_plan']['plan']['scheduled'] == plan['scheduled']
    shown = frames(app)
    for section in ('scheduled', 'unscheduled', 'progress', 'legend'):
        assert view[section] in shown, section
        for row in view[section]:
            assert '| ' + ' | '.join(str(value) for value in row.values()) + ' |' in chat, (section, row)
    warnings = [item.value for item in app.warning]
    for text in view['warnings']:
        assert text in warnings and f'- {text}' in chat
    captions = [item.value for item in app.caption]
    for key in ('notice', 'basis', 'footnote'):
        assert view[key] in captions and view[key] in chat, key
    assert '（部分）' in chat or not any(item['partial'] for item in plan['scheduled'])
