"""English interface, workload overview and per-answer evidence."""
import ast
import re

import pytest
from streamlit.testing.v1 import AppTest

from tronclass.config import ROOT
from tronclass.contracts import AnswerResult
from tronclass.i18n import EN, tr, tr_message
from tronclass.plan_response import render_plan
from tronclass.planning import build_plan
from tronclass.workload import task_risks, workload_summary

CJK = re.compile(r"[一-鿿]")
UI_FILES = ["app.py", "tronclass/planner_ui.py", "tronclass/chat_ui.py", "tronclass/plan_response.py",
            "tronclass/task_presentation.py", "tronclass/workload_view.py"]
NOW = "2026-10-31T09:00:00+08:00"


def task(key, minutes, deadline, **extra):
    return {**dict(task_id=key, title=f"Task {key}", source="personal", deadline=deadline, estimated_minutes=minutes,
                   importance=2, status="pending", dependencies=[]), **extra}


def slot(key, day, start, end):
    return dict(slot_id=key, start_at=f"{day}T{start}:00+08:00", end_at=f"{day}T{end}:00+08:00")


def literal_tr_keys(path):
    tree = ast.parse((ROOT / path).read_text(encoding="utf-8"))
    for node in ast.walk(tree):
        if isinstance(node, ast.Call) and getattr(node.func, "id", None) == "tr" and node.args:
            if isinstance(node.args[0], ast.Constant) and isinstance(node.args[0].value, str):
                yield node.args[0].value


def test_every_interface_string_has_an_english_translation():
    keys = {key for path in UI_FILES for key in literal_tr_keys(path)}
    tree = ast.parse((ROOT / "app.py").read_text(encoding="utf-8"))
    for node in tree.body:
        if isinstance(node, ast.Assign) and node.targets[0].id in {"SECTIONS", "THINKING_LABELS", "COLUMN_NAMES"}:
            mapping = ast.literal_eval(node.value)
            keys |= set(mapping if node.targets[0].id == "SECTIONS" else mapping.values())
    from tronclass.planner_ui import LOG_CHANNELS, LOG_DECISIONS, LOG_FILTERS, RISKS, SOURCES
    from tronclass.plan_response import legend
    from tronclass.planning import IMPORTANCE, STATUSES
    from tronclass.workload_view import ISSUE_TEXT
    from tronclass.review import VERIFICATION_PHRASES
    keys |= {*RISKS.values(), *SOURCES.values(), *IMPORTANCE.values(), *STATUSES.values(), *ISSUE_TEXT.values(),
             *LOG_FILTERS.values(), *LOG_CHANNELS.values(), *LOG_DECISIONS.values(),
             *(value for row in legend("zh") for value in row.values()),
             *VERIFICATION_PHRASES, "未驗證（System 1）", "尚未獨立查證"}
    missing = sorted(key for key in keys if CJK.search(key) and key not in EN)
    assert not missing
    assert not [value for value in EN.values() if CJK.search(value)]


def test_translation_table_has_no_duplicate_keys():
    tree = ast.parse((ROOT / "tronclass/i18n.py").read_text(encoding="utf-8"))
    table = next(node.value for node in tree.body if isinstance(node, ast.Assign) and node.targets[0].id == "EN")
    keys = [key.value for key in table.keys]
    assert len(keys) == len(set(keys))


def test_chinese_stays_the_source_and_unknown_backend_messages_are_not_half_translated():
    assert tr("產生任務排序", "zh") == "產生任務排序"
    assert tr("產生任務排序", "en") == "Generate schedule"
    assert tr("{minutes} 分鐘", "en", minutes=5) == "5 min"
    message = "無法連線 Ollama。找不到主機（DNS）；請確認網址拼字與目前入口，或改用其他網路／DNS。"
    assert tr_message(message, "en").startswith("Cannot connect to Ollama: host not found (DNS)")
    assert not CJK.search(tr_message(message, "en"))
    assert tr_message("模型服務回傳 HTTP 530。遠端入口已失效或離線，請向負責人取得目前入口。", "en") == (
        "The model service returned HTTP 530. The remote entry has expired or is offline; ask the owner for the current one.")
    unknown = "完全未知的錯誤訊息"
    assert tr_message(unknown, "en") == f"{unknown} (message in Chinese)"
    assert tr_message(message, "zh") == message


def test_workload_compares_remaining_work_with_time_before_each_deadline():
    tasks = [task("A", 60, "2026-10-31T20:00:00+08:00"), task("B", 90, "2026-11-01T12:00:00+08:00"),
             task("C", 30, None), task("D", 30, "2026-10-31T08:00:00+08:00"),
             task("E", 30, "2026-11-02T12:00:00+08:00", remaining_minutes=None),
             task("F", 45, "2026-10-31T19:00:00+08:00", status="done")]
    # Overlapping slots count once: 18:00-20:00 gives 120 minutes, not 180.
    slots = [slot("1", "2026-10-31", "18:00", "20:00"), slot("2", "2026-10-31", "19:00", "20:00")]
    risks = task_risks(tasks, slots, NOW)
    assert risks == {"A": "ok", "B": "at_risk", "C": "no_deadline", "D": "overdue", "E": "needs_estimate"}
    summary = workload_summary(tasks, slots, NOW)
    assert summary["remaining_minutes"] == 210 and summary["unestimated_tasks"] == 1
    assert summary["available_minutes"] == 120 and summary["open_tasks"] == 5
    assert summary["overdue"] == ["D"] and summary["at_risk"] == ["B"]
    # A deadline before the registered slot leaves no usable time.
    assert task_risks([task("G", 30, "2026-10-31T17:00:00+08:00")], slots, NOW) == {"G": "at_risk"}


def test_english_plan_text_contains_no_chinese_when_task_names_are_english():
    goal = dict(goal_id="g1", title="Pass statistics", priority=3, course_id=None, active=True)
    tasks = [task("A", 30, "2026-10-31T19:00:00+08:00", goal_ids=["g1"]),
             task("B", 120, "2026-10-31T21:00:00+08:00", dependencies=["A"]),
             task("C", 30, "2026-11-03T12:00:00+08:00"), task("W", 30, None, status="waiting")]
    plan = build_plan(tasks, [slot("1", "2026-10-31", "18:00", "20:00")], "2026-10-31", NOW, 120, goals=[goal])
    english = render_plan(plan, lang="en")
    assert not CJK.search(english), english
    assert "Planned for 2026-10-31" in english and "Linked learning goal: Pass statistics." in english
    assert "Work is left unscheduled on the due date" in english
    chinese = render_plan(plan)
    assert "預計安排" in chinese and "目前已保存的實際進度" in chinese


@pytest.fixture
def english(monkeypatch):
    monkeypatch.setenv("TRONCLASS_UI_LANGUAGE", "en")


def interface_labels(app):
    labels = [*(item.label for item in app.button), *(item.label for item in app.selectbox),
              *(item.label for item in app.checkbox), *(item.label for item in app.number_input),
              *(item.label for item in app.text_input), *(item.label for item in app.date_input),
              *(item.label for item in app.expander), *(item.label for item in app.metric),
              *(item.value for item in app.subheader), *(item.value for item in app.title),
              *(tab.label for tab in app.tabs)]
    return [label for label in labels if label != "Language / 語言"]


def test_english_is_the_default_interface_and_the_switch_restores_chinese(english):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25).run()
    assert not app.exception
    assert app.title[0].value == "📚 TronClass Study Assistant"
    assert [tab.label for tab in app.tabs] == ["Ask", "Course data", "Tasks & schedule"]
    assert not [label for label in interface_labels(app) if CJK.search(label)]
    assert [metric.label for metric in app.metric][:4] == [
        "Remaining work", "Available, next 7 days", "Work due within 7 days", "Tasks at risk"]
    assert app.metric[0].value == "4 h 0 min" and app.metric[3].value == "3"
    assert any("Not enough time before the deadline" in item.value for item in app.warning)
    app.selectbox(key="ui_language").select("zh").run()
    assert not app.exception
    assert app.title[0].value == "📚 TronClass 課業助理"
    assert [tab.label for tab in app.tabs] == ["課業問答", "資料查詢", "待辦與時段"]


def test_english_schedule_shows_plan_progress_and_stale_notice(english):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25).run()
    assert any("Generate schedule" in item.value for item in app.info)
    next(item for item in app.button if item.label == "Generate schedule").click().run()
    assert not app.exception and not app.error
    assert any(item.value == "**Planned for 2026-10-31**" for item in app.markdown)
    assert any(item.value == "**Saved progress**" for item in app.markdown)
    plan_metrics = {metric.label: metric.value for metric in app.metric}
    assert (plan_metrics["Registered free time"], plan_metrics["Planned"], plan_metrics["Unplanned budget"]) == (
        "2 h 0 min", "2 h 0 min", "0 min")
    app.text_input(key="task_title").set_value("New task")
    next(item for item in app.button if item.label == "Add task").click().run()
    assert any("out of date" in item.value for item in app.warning)


def test_deadline_inputs_appear_only_when_a_deadline_is_set(english):
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25).run()
    assert any(item.key == "task_due_day" for item in app.date_input)
    app.checkbox(key="task_has_deadline").uncheck().run()
    assert not any(item.key == "task_due_day" for item in app.date_input)
    assert not any(item.key == "task_due_time" for item in app.time_input)
    app.text_input(key="task_title").set_value("No deadline task")
    next(item for item in app.button if item.label == "Add task").click().run()
    assert not app.exception and not app.error
    from tronclass.config import Settings
    from tronclass.mcp_bridge import call_mcp
    state, _ = call_mcp(Settings(), "planning_state")
    assert next(t for t in state["tasks"] if t["title"] == "No deadline task")["deadline"] is None


def test_every_answer_keeps_its_own_sources_and_summary(monkeypatch, english):
    import tronclass.factory
    answers = iter(["first answer", "second answer"])

    class Backend:
        def answer(self, request, progress=None):
            return AnswerResult(next(answers), "fixture", 0.01, "data-hash", "prompt-hash",
                                tool_calls=[{"tool": "announcements", "course_id": "C01"}],
                                sources=[{"tool": "announcements", "course_id": "C01", "id": "A04", "title": "notice"}])

    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    monkeypatch.setattr(tronclass.factory, "create_backend", lambda settings, **kwargs: Backend())
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    app.chat_input[0].set_value("first").run()
    app.chat_input[0].set_value("second").run()
    assert not app.exception
    labels = [item.label for item in app.expander]
    assert "Sources and tool log (answer 1)" in labels and "Sources and tool log (answer 2)" in labels
    assert sum("Unverified (System 1)" in item.value for item in app.caption) == 2


def test_english_plan_uses_english_labels_for_same_name_tasks():
    from tronclass.plan_response import plan_view
    from tronclass.task_presentation import task_labels
    tasks = [task("A", 60, None, title="Same", remaining_minutes=40, completed_minutes=20),
             task("B", 60, None, title="Same", remaining_minutes=50, completed_minutes=10)]
    plan = build_plan(tasks, [slot("1", "2026-10-31", "18:00", "20:00")], "2026-10-31", NOW, 120)
    assert CJK.search(str(plan["display_names"]))  # the tool's own labels stay Chinese for the chat answer
    view = plan_view(plan, lang="en", names=task_labels(tasks, lang="en"))
    shown = [row["Task"] for row in view["progress"]]
    assert shown == ["Same (40 min left; 20 min spent)", "Same (50 min left; 10 min spent)"]
