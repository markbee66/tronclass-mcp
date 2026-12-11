"""Workload analysis: remaining work, registered time, gap, and why work cannot fit."""
import asyncio
import json

import pytest
from streamlit.testing.v1 import AppTest

from tronclass.assistant import parse_plan
from tronclass.config import ROOT, Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError
from tronclass.mcp_bridge import McpGateway, call_mcp
from tronclass.planning import build_plan
from tronclass.workload import task_risks, workload_analysis, workload_summary
from tronclass.workload_view import ISSUE_TEXT, render_workload, workload_view

NOW = "2026-10-31T09:00:00+08:00"


def task(key, minutes, deadline, **extra):
    return {**dict(task_id=key, title=f"任務{key}", source="personal", deadline=deadline, estimated_minutes=minutes,
                   importance=2, status="pending", dependencies=[]), **extra}


def slot(key, day, start, end):
    return dict(slot_id=key, start_at=f"{day}T{start}:00+08:00", end_at=f"{day}T{end}:00+08:00")


def scenario():
    tasks = [
        task("O", 30, "2026-10-31T08:00:00+08:00"),
        task("W", 30, "2026-10-31T19:00:00+08:00", status="waiting"),
        task("A", 60, "2026-10-31T20:00:00+08:00"),
        task("U", None, "2026-11-01T10:00:00+08:00", remaining_minutes=None),
        task("B", 90, "2026-11-01T12:00:00+08:00", dependencies=["A"]),
        task("N", 30, None),
        task("L", 50, "2026-11-20T12:00:00+08:00"),
        task("D", 40, "2026-10-31T18:30:00+08:00", status="done"),
    ]
    # Overlapping slots count once: 18:00-20:00 is 120 minutes, not 180.
    slots = [slot("1", "2026-10-31", "18:00", "20:00"), slot("2", "2026-10-31", "19:00", "20:00"),
             slot("3", "2026-11-01", "08:00", "09:00")]
    return tasks, slots


def test_analysis_totals_gap_checkpoints_and_task_issues():
    tasks, slots = scenario()
    result = workload_analysis(tasks, slots, NOW, "2026-11-01")
    assert result["until"] == "2026-11-02T00:00:00+08:00"
    assert [row["task_id"] for row in result["tasks"]] == ["O", "W", "A", "U", "B"]
    assert result["remaining_minutes"] == 210 and result["required_minutes"] == 210
    assert result["available_minutes"] == 180
    assert result["gap_minutes"] == 30 and result["spare_minutes"] == 0
    assert result["waiting_task_ids"] == ["W"] and result["unestimated_task_ids"] == ["U"]
    assert result["no_deadline_task_ids"] == ["N"] and result["later_task_ids"] == ["L"]
    assert [(c["deadline"][:16], c["required_minutes"], c["available_minutes"], c["shortfall_minutes"])
            for c in result["checkpoints"]] == [
        ("2026-10-31T19:00", 60, 60, 0), ("2026-10-31T20:00", 120, 120, 0),
        ("2026-11-01T10:00", 120, 180, 0), ("2026-11-01T12:00", 210, 180, 30)]
    assert result["first_shortfall"]["deadline"].startswith("2026-11-01T12:00")
    issues = {row["task_id"]: row["issues"] for row in result["tasks"]}
    assert issues == {"O": ["overdue"], "W": ["waiting"], "A": [], "U": ["needs_estimate"], "B": ["insufficient_time"]}
    b = next(row for row in result["tasks"] if row["task_id"] == "B")
    assert b["shortfall_minutes"] == 30 and b["required_minutes"] == 150


def test_unfinished_prerequisite_counts_before_the_dependent_deadline():
    tasks = [task("A", 30, "2026-10-31T20:00:00+08:00", dependencies=["P"]),
             task("P", 60, "2026-11-05T20:00:00+08:00")]
    slots = [slot("1", "2026-10-31", "18:00", "19:00")]
    result = workload_analysis(tasks, slots, NOW, "2026-10-31")
    row = result["tasks"][0]
    assert row["task_id"] == "A" and row["required_minutes"] == 90
    assert row["issues"] == ["insufficient_time"] and row["shortfall_minutes"] == 30
    # Prerequisite work outside the range still has to happen first.
    assert result["required_minutes"] == 90 and result["later_task_ids"] == ["P"]
    assert task_risks(tasks, slots, NOW)["A"] == "at_risk"


def test_blocked_prerequisites_are_named_and_cycles_do_not_loop():
    tasks = [task("W", 30, "2026-11-02T12:00:00+08:00", status="waiting"),
             task("B", 30, "2026-11-01T12:00:00+08:00", dependencies=["W"]),
             task("M", 30, "2026-11-01T12:00:00+08:00", dependencies=["MISSING"]),
             task("X", 30, "2026-11-01T12:00:00+08:00", dependencies=["Y"]),
             task("Y", 30, "2026-11-01T12:00:00+08:00", dependencies=["X"])]
    result = workload_analysis(tasks, [slot("1", "2026-10-31", "18:00", "22:00")], NOW, "2026-11-02")
    rows = {row["task_id"]: row for row in result["tasks"]}
    assert rows["B"]["issues"] == ["blocked_by_dependency"] and rows["B"]["blocked_by"] == ["W"]
    assert rows["M"]["blocked_by"] == ["MISSING"]
    assert rows["X"]["blocked_by"] == ["Y"] and rows["Y"]["blocked_by"] == ["X"]
    assert rows["W"]["issues"] == ["waiting"]


def test_no_registered_time_and_zero_remaining_are_reported():
    tasks = [task("G", 30, "2026-10-31T17:00:00+08:00"),
             task("Z", 30, "2026-10-31T21:00:00+08:00", remaining_minutes=0)]
    result = workload_analysis(tasks, [slot("1", "2026-10-31", "18:00", "20:00")], NOW, "2026-10-31")
    rows = {row["task_id"]: row["issues"] for row in result["tasks"]}
    assert rows == {"G": ["no_availability"], "Z": ["zero_remaining"]}


def test_range_must_end_after_the_reference_time():
    with pytest.raises(ValueError):
        workload_analysis([], [], NOW, "2026-10-30")


def test_reason_wording_matches_the_schedule():
    tasks = [task("W", 30, "2026-10-31T21:00:00+08:00", status="waiting"),
             task("U", None, "2026-10-31T21:00:00+08:00", remaining_minutes=None),
             task("B", 30, "2026-10-31T21:00:00+08:00", dependencies=["W"])]
    slots = [slot("1", "2026-10-31", "18:00", "20:00")]
    plan = {item["task_id"]: item["reason"] for item in build_plan(tasks, slots, "2026-10-31", NOW)["unscheduled"]}
    view = workload_view(workload_analysis(tasks, slots, NOW, "2026-10-31"), lang="zh")
    shown = {row["task_id"]: row["reason_text"] for row in view["rows"]}
    assert plan["W"] in shown["W"] and plan["U"] in shown["U"] and plan["B"] in shown["B"]
    assert ISSUE_TEXT["waiting"] == plan["W"]


def test_existing_risk_codes_and_summary_fields_are_kept():
    tasks = [task("A", 60, "2026-10-31T20:00:00+08:00"), task("B", 90, "2026-11-01T12:00:00+08:00"),
             task("C", 30, None), task("D", 30, "2026-10-31T08:00:00+08:00"),
             task("E", 30, "2026-11-02T12:00:00+08:00", remaining_minutes=None),
             task("W", 30, "2026-10-31T19:00:00+08:00", status="waiting")]
    slots = [slot("1", "2026-10-31", "18:00", "20:00")]
    risks = task_risks(tasks, slots, NOW)
    assert risks == {"A": "ok", "B": "at_risk", "C": "no_deadline", "D": "overdue", "E": "needs_estimate", "W": "waiting"}
    summary = workload_summary(tasks, slots, NOW)
    assert summary["remaining_minutes"] == 240 and summary["available_minutes"] == 120
    # Within 7 days: D 30 + W 30 + A 60 + B 90 = 210 needed against 120 registered.
    assert summary["gap_minutes"] == 90 and summary["waiting_tasks"] == 1


def test_markdown_answer_has_totals_reasons_and_no_scheduling_claim():
    tasks, slots = scenario()
    text = render_workload(workload_analysis(tasks, slots, NOW, "2026-11-01"))
    assert "工作負擔分析" in text and "時間缺口 30 分鐘" in text
    assert "任務目前等待中。" in text and "缺少預估工時" in text and "缺 30 分鐘" in text
    assert "不是排程" in text and "任務W" in text and "任務N" in text
    english = render_workload(workload_analysis(tasks, slots, NOW, "2026-11-01"), lang="en")
    assert "Time gap 30 min" in english


def test_query_plan_accepts_a_range_date_for_workload_only():
    calls, _ = parse_plan(json.dumps({"calls": [{"tool": "workload_overview", "course_id": None,
                                                 "date": "2026-11-07", "time_budget_minutes": None}], "reply": ""}), {"C01"})
    assert calls == [{"tool": "workload_overview", "course_id": None, "date": "2026-11-07"}]
    with pytest.raises(ModelError):
        parse_plan(json.dumps({"calls": [{"tool": "workload_overview", "course_id": None,
                                          "date": None, "time_budget_minutes": 60}], "reply": ""}), {"C01"})


def test_workload_tool_over_real_stdio():
    async def run():
        async with McpGateway(Settings(), in_process=False) as gateway:
            assert gateway.tools["workload_overview"].annotations.read_only_hint is True
            return await gateway.call("workload_overview", {"date": "2026-11-01"})
    result = asyncio.run(run())
    assert result["available_minutes"] == 120
    assert {row["task_id"] for row in result["tasks"]} == {"P01", "P02", "P03", "P04"}
    assert result["waiting_task_ids"] == ["P04"] and result["later_task_ids"] == ["P06"]


def test_chat_workload_answer_is_rendered_without_a_second_model_request():
    class Model:
        calls = 0

        def complete(self, messages, *, response_schema=None):
            self.calls += 1
            assert response_schema and "workload_overview" in messages[0]["content"]
            return Completion(json.dumps({"calls": [{"tool": "workload_overview", "course_id": None,
                                                     "date": None, "time_budget_minutes": None}], "reply": "",
                                          "focus_action": "clear", "focus": {"candidates": [], "confirmed": False}}),
                              "fixture", {})
    model = Model()
    settings = Settings()
    result = create_backend(settings, client=model).answer(
        AnswerRequest("這週我的工作量排得完嗎？", settings.student_id, settings.reference_time))
    assert model.calls == 1
    assert result.metadata["answer_source"] == "workload_overview" and result.metadata["model_calls"] == 2  # + reviewer
    assert "工作負擔分析" in result.answer and "時間缺口" in result.answer


def test_planner_tab_shows_workload_analysis_and_header_gap():
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=25).run()
    assert not app.exception and not app.error
    assert "時間缺口" in [metric.label for metric in app.metric]
    assert any(item.value == "工作負擔分析" for item in app.subheader)
    app.date_input(key="workload_until").set_value(__import__("datetime").date(2026, 11, 1)).run()
    assert not app.exception and not app.error
    tables = [frame.value for frame in app.dataframe]
    assert any("無法如期完成或安排的原因" in table.columns for table in tables)
