from copy import deepcopy

import pytest

from tronclass.planning import PlannerRepository, build_plan


NOW = "2026-10-31T09:00:00+08:00"
DAY = "2026-10-31"


def test_two_hour_fixture_plan_respects_time_and_dependencies(tmp_path):
    repository = PlannerRepository(tmp_path / "planner.db", "S11200001")
    state = repository.state()
    result = build_plan(state["tasks"], state["availability"], DAY, NOW, 120)
    assert [task["task_id"] for task in result["scheduled"]] == ["P01", "P03"]
    assert result["total_minutes"] == 120
    assert result["available_minutes"] == 120
    assert result["remaining_minutes"] == 0
    assert all(task["reason"] for task in result["scheduled"])
    assert "P04" not in {task["task_id"] for task in result["scheduled"]}
    assert "P05" not in {task["task_id"] for task in result["scheduled"]}


def test_planner_changes_persist_and_are_scoped_to_one_student(tmp_path):
    path = tmp_path / "planner.db"
    repository = PlannerRepository(path, "S11200001")
    task = repository.add_task("新增個人任務", 20, 2, None, "personal", [])
    repository.set_status(task["task_id"], "done")
    reopened = PlannerRepository(path, "S11200001")
    assert next(item for item in reopened.state()["tasks"] if item["task_id"] == task["task_id"])["status"] == "done"
    other = PlannerRepository(path, "OTHER")
    assert other.state()["tasks"] == []
    with pytest.raises(ValueError):
        other.set_status(task["task_id"], "pending")
    assert len([item for item in reopened.state()["tasks"] if item["task_id"] == "P01"]) == 1


def test_overlapping_slots_are_merged_and_work_can_span_a_break(tmp_path):
    repository = PlannerRepository(tmp_path / "planner.db", "S11200001")
    tasks = repository.state()["tasks"][:1]
    tasks[0]["estimated_minutes"] = 90
    tasks[0]["remaining_minutes"] = 90
    slots = [
        {"start_at": "2026-10-31T10:00:00+08:00", "end_at": "2026-10-31T11:00:00+08:00"},
        {"start_at": "2026-10-31T10:30:00+08:00", "end_at": "2026-10-31T11:00:00+08:00"},
        {"start_at": "2026-10-31T12:00:00+08:00", "end_at": "2026-10-31T12:30:00+08:00"},
    ]
    result = build_plan(tasks, slots, DAY, NOW, 120)
    assert result["available_minutes"] == result["total_minutes"] == 90
    assert [segment["minutes"] for segment in result["scheduled"][0]["segments"]] == [60, 30]
    assert result["scheduled"][0]["segments"][1]["start_at"].startswith("2026-10-31T12:00")


def test_missing_estimates_cycles_and_past_slots_do_not_produce_an_invented_schedule(tmp_path):
    repository = PlannerRepository(tmp_path / "planner.db", "S11200001")
    state = repository.state()
    tasks = deepcopy(state["tasks"][:3])
    tasks[0]["dependencies"] = [tasks[1]["task_id"]]
    tasks[1]["dependencies"] = [tasks[0]["task_id"]]
    tasks[2]["estimated_minutes"] = None
    tasks[2]["remaining_minutes"] = None
    result = build_plan(tasks, state["availability"], DAY, NOW, 120)
    assert result["scheduled"] == []
    assert len(result["unscheduled"]) == 3
    result = build_plan(state["tasks"], state["availability"], DAY, "2026-10-31T20:30:00+08:00", 120)
    assert result["available_minutes"] == 0 and result["scheduled"] == []


def test_invalid_input_is_rejected_without_partly_saving_data(tmp_path):
    repository = PlannerRepository(tmp_path / "planner.db", "S11200001")
    before = repository.state()
    with pytest.raises(ValueError):
        repository.add_task("無效工時", -1, 2, None, "personal", [])
    with pytest.raises(ValueError):
        repository.add_slot("2026-10-31T20:00:00+08:00", "2026-10-31T18:00:00+08:00")
    assert repository.state() == before
