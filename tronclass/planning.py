"""Persistent personal tasks and explainable scheduling within available time."""

import json
import os
import sqlite3
from contextlib import contextmanager
from datetime import date as calendar_date, datetime, time, timedelta
from pathlib import Path
from uuid import uuid4

from tronclass.config import ROOT


STATUSES = {"pending": "待辦", "in_progress": "進行中", "waiting": "等待中", "done": "已完成"}
IMPORTANCE = {1: "低", 2: "中", 3: "高"}
PLANNING_TOOLS = {
    "personal_tasks": "目前學生登錄的個人、課程與小組待辦，包含預估工時、截止時間、重要性及前置任務",
    "availability": "目前學生的可用時段，可依日期篩選",
    "task_plan": "根據可用時段與時間預算排序已登錄待辦，處理截止時間、重要性及前置任務，回傳具體安排與理由",
}


def planner_path():
    path = Path(os.getenv("TRONCLASS_PLANNER_DB_PATH", "app_data/planner.db")).expanduser()
    return (ROOT / path).resolve() if not path.is_absolute() else path.resolve()


def moment(value: str) -> datetime:
    result = datetime.fromisoformat(value)
    if result.tzinfo is None:
        raise ValueError("時間需包含時區。")
    return result


class PlannerRepository:
    def __init__(self, path: Path, student_id: str):
        self.path = Path(path).resolve()
        self.student_id = student_id
        self.path.parent.mkdir(parents=True, exist_ok=True)
        seed = json.loads((ROOT / "sample_data" / "planner.example.json").read_text(encoding="utf-8"))
        with self.connect() as con:
            con.executescript("""
                CREATE TABLE IF NOT EXISTS tasks (
                    student_id TEXT NOT NULL, task_id TEXT NOT NULL, data TEXT NOT NULL,
                    PRIMARY KEY(student_id, task_id));
                CREATE TABLE IF NOT EXISTS availability (
                    student_id TEXT NOT NULL, slot_id TEXT NOT NULL, start_at TEXT NOT NULL, end_at TEXT NOT NULL,
                    PRIMARY KEY(student_id, slot_id));
                CREATE TABLE IF NOT EXISTS seeded (student_id TEXT PRIMARY KEY);
            """)
            con.execute("BEGIN IMMEDIATE")
            if con.execute("SELECT 1 FROM seeded WHERE student_id = ?", (student_id,)).fetchone():
                return
            if student_id == seed["student_id"]:
                con.executemany("INSERT INTO tasks VALUES (?, ?, ?)", [
                    (student_id, task["task_id"], json.dumps(task, ensure_ascii=False)) for task in seed["tasks"]])
                con.executemany("INSERT INTO availability VALUES (?, ?, ?, ?)", [
                    (student_id, slot["slot_id"], slot["start_at"], slot["end_at"]) for slot in seed["availability"]])
            con.execute("INSERT INTO seeded VALUES (?)", (student_id,))

    @contextmanager
    def connect(self):
        con = sqlite3.connect(self.path, timeout=10)
        con.row_factory = sqlite3.Row
        try:
            with con:
                yield con
        finally:
            con.close()

    def state(self):
        with self.connect() as con:
            con.execute("BEGIN")
            tasks = [json.loads(row[0]) for row in con.execute(
                "SELECT data FROM tasks WHERE student_id = ? ORDER BY rowid", (self.student_id,))]
            slots = [dict(row) for row in con.execute(
                "SELECT slot_id, start_at, end_at FROM availability WHERE student_id = ? ORDER BY start_at, slot_id",
                (self.student_id,))]
        return {"tasks": tasks, "availability": slots}

    def add_task(self, title, estimated_minutes, importance, deadline, source, dependencies):
        if not isinstance(title, str) or not title.strip():
            raise ValueError("請填寫待辦名稱。")
        if estimated_minutes is not None and (type(estimated_minutes) is not int or estimated_minutes < 1):
            raise ValueError("預估工時需為正整數分鐘。")
        if type(importance) is not int or importance not in IMPORTANCE or source not in {"personal", "group", "course"}:
            raise ValueError("重要性或來源無效。")
        if deadline:
            moment(deadline)
        existing = {task["task_id"] for task in self.state()["tasks"]}
        if not isinstance(dependencies, list) or any(task_id not in existing for task_id in dependencies):
            raise ValueError("前置任務需屬於目前學生。")
        task = {"task_id": str(uuid4()), "title": title.strip(), "estimated_minutes": estimated_minutes,
                "importance": importance, "deadline": deadline, "source": source,
                "dependencies": list(dict.fromkeys(dependencies)), "status": "pending"}
        with self.connect() as con:
            con.execute("INSERT INTO tasks VALUES (?, ?, ?)",
                        (self.student_id, task["task_id"], json.dumps(task, ensure_ascii=False)))
        return task

    def set_status(self, task_id, status):
        if status not in STATUSES:
            raise ValueError("任務狀態無效。")
        with self.connect() as con:
            con.execute("BEGIN IMMEDIATE")
            row = con.execute("SELECT data FROM tasks WHERE student_id = ? AND task_id = ?",
                              (self.student_id, task_id)).fetchone()
            if row is None:
                raise ValueError("找不到目前學生的任務。")
            task = json.loads(row[0])
            task["status"] = status
            con.execute("UPDATE tasks SET data = ? WHERE student_id = ? AND task_id = ?",
                        (json.dumps(task, ensure_ascii=False), self.student_id, task_id))
        return task

    def add_slot(self, start_at, end_at):
        if moment(end_at) <= moment(start_at):
            raise ValueError("結束時間需晚於開始時間。")
        slot = {"slot_id": str(uuid4()), "start_at": start_at, "end_at": end_at}
        with self.connect() as con:
            con.execute("INSERT INTO availability VALUES (?, ?, ?, ?)",
                        (self.student_id, slot["slot_id"], start_at, end_at))
        return slot

    def remove_slot(self, slot_id):
        with self.connect() as con:
            result = con.execute("DELETE FROM availability WHERE student_id = ? AND slot_id = ?",
                                 (self.student_id, slot_id))
            if result.rowcount != 1:
                raise ValueError("找不到目前學生的可用時段。")
        return {"removed": True}


def build_plan(tasks, availability, day, reference_time, budget_minutes=None):
    now = moment(reference_time)
    start = datetime.combine(calendar_date.fromisoformat(day), time.min, tzinfo=now.tzinfo)
    end = start + timedelta(days=1)
    if budget_minutes is not None and (type(budget_minutes) is not int or budget_minutes < 1):
        raise ValueError("可用分鐘需為正整數。")
    intervals = sorted((max(moment(slot["start_at"]), start, now), min(moment(slot["end_at"]), end))
                       for slot in availability)
    merged = []
    for begin, finish in intervals:
        if finish <= begin:
            continue
        if merged and begin <= merged[-1][1]:
            merged[-1][1] = max(merged[-1][1], finish)
        else:
            merged.append([begin, finish])
    available = sum(int((finish - begin).total_seconds() // 60) for begin, finish in merged)
    capacity = min(available, budget_minutes) if budget_minutes is not None else available
    remaining = capacity
    completed = {task["task_id"] for task in tasks if task["status"] == "done"}
    pending = sorted((task for task in tasks if task["status"] != "done"), key=lambda task: (
        moment(task["deadline"]).timestamp() if task["deadline"] else float("inf"),
        -task["importance"], task["task_id"]))
    scheduled, unscheduled = [], []
    while pending:
        ready = next((task for task in pending if all(key in completed for key in task["dependencies"])), None)
        if ready is None:
            unscheduled.extend({**task, "reason": "前置任務尚未完成、缺少紀錄或形成循環。"} for task in pending)
            break
        pending.remove(ready)
        minutes = ready["estimated_minutes"]
        reason = ""
        if ready["status"] == "waiting":
            reason = "任務目前等待中。"
        elif minutes is None:
            reason = "缺少預估工時，請補上分鐘數。"
        elif minutes > remaining:
            reason = "剩餘可用時間不足以完成此任務。"
        if reason:
            unscheduled.append({**ready, "reason": reason})
            continue
        duration = minutes
        segments = []
        for interval in merged:
            amount = min(duration, int((interval[1] - interval[0]).total_seconds() // 60))
            if amount:
                finish = interval[0] + timedelta(minutes=amount)
                segments.append({"start_at": interval[0].isoformat(), "end_at": finish.isoformat(), "minutes": amount})
                interval[0] = finish
                duration -= amount
            if duration == 0:
                break
        remaining -= minutes
        completed.add(ready["task_id"])
        scheduled.append({**ready, "minutes": minutes, "segments": segments,
                          "late": bool(ready["deadline"] and moment(segments[-1]["end_at"]) > moment(ready["deadline"])),
                          "reason": f"依截止時間與重要性排序，重要性{IMPORTANCE[ready['importance']]}，前置任務已滿足。"})
    return {"date": day, "reference_time": reference_time, "scope": "已登錄的個人、課程與小組待辦",
            "time_budget_minutes": budget_minutes, "available_minutes": available, "total_minutes": capacity - remaining,
            "remaining_minutes": remaining, "scheduled": scheduled, "unscheduled": unscheduled}
