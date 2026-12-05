from streamlit.testing.v1 import AppTest

from tronclass.config import ROOT


def button(app, label):
    return next(item for item in app.button if item.label == label)


def test_website_builds_a_two_hour_plan_and_persists_task_changes_without_a_model():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25).run()
    assert not app.exception and not app.error
    assert any("MCP 已連線" in caption.value for caption in app.caption)
    button(app, "產生任務排序").click().run()
    assert not app.exception and not app.error
    plan = app.session_state["daily_plan"]["plan"]
    assert plan["total_minutes"] == 120
    assert [task["task_id"] for task in plan["scheduled"]] == ["P01", "P03"]
    app.text_input(key="task_title").set_value("測試新增待辦")
    button(app, "新增待辦").click().run()
    assert not app.exception and not app.error
    task_selector = next(item for item in app.selectbox if item.label == "更新任務")
    new_id = next(value for value in task_selector.options if "測試新增待辦" in value)
    task_selector.select(new_id).run()
    next(item for item in app.selectbox if item.label == "任務狀態").select("done")
    button(app, "儲存任務狀態").click().run()
    assert not app.exception and not app.error


def test_page_reruns_and_planner_writes_share_the_same_mcp_session():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25).run()
    host = app.session_state["_mcp_host"]
    app.run()
    assert app.session_state["_mcp_host"] is host
    app.text_input(key="task_title").set_value("保持連線新增待辦")
    button(app, "新增待辦").click().run()
    assert not app.exception and not app.error
    assert app.session_state["_mcp_host"] is host
    assert any("保持連線新增待辦" in item for item in next(s for s in app.selectbox if s.label == "更新任務").options)
