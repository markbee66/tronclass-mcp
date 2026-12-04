"""Local MCP server with a host-bound student identity and data paths."""

import argparse
import logging
from datetime import datetime

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from tronclass.config import Settings
from tronclass.database import CourseRepository, DATASETS
from tronclass.planning import PLANNING_TOOLS, PlannerRepository, build_plan, planner_path


def create_server(settings):
    course = CourseRepository(settings.db_path)
    planner = PlannerRepository(planner_path(), settings.student_id)
    student = settings.student_id
    course.visible_courses(student)  # Fail before serving an unknown student.
    server = MCPServer("TronClass 學習與任務助理")
    readonly = ToolAnnotations(read_only_hint=True, open_world_hint=False)

    def course_query(section):
        def query(course_id: str | None = None) -> dict:
            return {"records": course.course_records(student, course_id, section)}
        return query

    for section, description in DATASETS.items():
        server.tool(name=section, description=description, annotations=readonly)(course_query(section))

    def global_scope(course_id):
        if course_id is not None:
            raise ValueError("個人待辦與可用時段使用學生範圍，course_id 請填 null。")

    @server.tool(description=PLANNING_TOOLS["personal_tasks"], annotations=readonly)
    def personal_tasks(course_id: str | None = None) -> dict:
        global_scope(course_id)
        return {"records": planner.state()["tasks"]}

    @server.tool(description=PLANNING_TOOLS["availability"], annotations=readonly)
    def availability(course_id: str | None = None, date: str | None = None) -> dict:
        global_scope(course_id)
        slots = planner.state()["availability"]
        if date is not None:
            target = datetime.fromisoformat(date).date()
            slots = [slot for slot in slots if datetime.fromisoformat(slot["start_at"]).date() <= target
                     <= datetime.fromisoformat(slot["end_at"]).date()]
        return {"records": slots}

    @server.tool(description=PLANNING_TOOLS["task_plan"], annotations=readonly)
    def task_plan(course_id: str | None = None, date: str | None = None,
                  time_budget_minutes: int | None = None) -> dict:
        global_scope(course_id)
        state = planner.state()
        day = date or datetime.fromisoformat(settings.reference_time).date().isoformat()
        return build_plan(state["tasks"], state["availability"], day, settings.reference_time, time_budget_minutes)

    @server.tool(description="讀取目前學生的待辦與全部可用時段", annotations=readonly)
    def planning_state() -> dict:
        return planner.state()

    @server.tool(description="新增目前學生的待辦，由網站表單明確送出")
    def add_personal_task(title: str, estimated_minutes: int | None, importance: int,
                          deadline: str | None, source: str, dependencies: list[str]) -> dict:
        return planner.add_task(title, estimated_minutes, importance, deadline, source, dependencies)

    @server.tool(description="更新目前學生的任務狀態，由網站表單明確送出")
    def set_task_status(task_id: str, status: str) -> dict:
        return planner.set_status(task_id, status)

    @server.tool(description="新增目前學生的可用時段，由網站表單明確送出")
    def add_availability(start_at: str, end_at: str) -> dict:
        return planner.add_slot(start_at, end_at)

    @server.tool(description="移除目前學生的可用時段，由網站按鈕明確送出")
    def remove_availability(slot_id: str) -> dict:
        return planner.remove_slot(slot_id)

    return server


def main():
    parser = argparse.ArgumentParser(description="以 stdio 提供本機 MCP 工具")
    parser.add_argument("--db", required=True)
    parser.add_argument("--student", required=True)
    parser.add_argument("--reference-time", required=True)
    args = parser.parse_args()
    logging.getLogger().setLevel(logging.ERROR)
    settings = Settings(db_path=args.db, student_id=args.student, reference_time=args.reference_time)
    create_server(settings).run(transport="stdio")


if __name__ == "__main__":
    main()
