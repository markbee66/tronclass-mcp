"""Local MCP server with a host-bound student identity and data paths."""

import argparse
import logging
from datetime import datetime

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from tronclass.config import Settings
from tronclass.database import CourseRepository, DATASETS
from tronclass.planning import PLANNING_TOOLS, PlannerRepository, build_plan, planner_path, revision


def create_server(settings):
    course = CourseRepository(settings.db_path)
    planner = PlannerRepository(planner_path(), settings.student_id)
    student = settings.student_id
    course.visible_courses(student)  # Fail before serving an unknown student.
    server = MCPServer("TronClass 學習與任務助理")
    readonly = ToolAnnotations(read_only_hint=True, open_world_hint=False)

    def course_query(section):
        def query(course_id: str | None = None) -> dict:
            data = {"records": course.course_records(student, course_id, section)}
            if section == 'assignments':
                data['official_announcements'] = course.course_records(student, course_id, 'announcements')
            return data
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
        return build_plan(state["tasks"], state["availability"], day, settings.reference_time, time_budget_minutes, goals=state['goals'])

    @server.tool(description=PLANNING_TOOLS['learning_goals'], annotations=readonly)
    def learning_goals(course_id: str | None = None) -> dict:
        global_scope(course_id)
        return {'records': planner.state()['goals']}

    @server.tool(description=PLANNING_TOOLS['course_work'], annotations=readonly)
    def course_work(course_id: str | None = None) -> dict:
        assignments = course.course_records(student, course_id, 'assignments')
        submissions = {s['assignment_id']:s for s in course.course_records(student, course_id, 'submissions')}
        announcements = course.course_records(student, course_id, 'announcements')
        tasks = {t.get('assignment_id'):t['task_id'] for t in planner.state()['tasks'] if t.get('assignment_id')}
        return {'records':[dict(a, submission_record=submissions.get(a['assignment_id']),
             announcements=[n for n in announcements if n['course_id']==a['course_id']],
             registered_task_id=tasks.get(a['assignment_id']),
             planning_note='原始 due 可能已被公告更正；匯入時請指定核對後期限與個人預估工時。') for a in assignments]}

    @server.tool(description=PLANNING_TOOLS['grade_overview'], annotations=readonly)
    def grade_overview(course_id: str | None = None) -> dict:
        items = course.course_records(student, course_id, 'student_grade_items')
        totals = {r['course_id']:r for r in course.course_records(student, course_id, 'student_course_grades')}
        records=[]
        for c in course.course_records(student, course_id, 'courses'):
            visible=[x for x in items if x['course_id']==c['course_id'] and x['score_published'] and x['score'] is not None]
            known=[x for x in visible if x['weight_percent'] is not None]
            records.append(dict(course_id=c['course_id'],name=c['name'],items=visible,
                published_weight_percent=round(sum(x['weight_percent'] for x in known),6),
                earned_points=round(sum(x['score']*x['weight_percent']/100 for x in known),6),
                missing_weight_ids=[x['grade_item_id'] for x in visible if x['weight_percent'] is None],
                final_grade=totals.get(c['course_id'],{}).get('final_grade'),
                note='以分項自身配分計算，不按目前資料筆數均分成績類別；未公布不等於零分。'))
        return {'records':records}

    @server.tool(description="讀取目前學生的待辦與全部可用時段", annotations=readonly)
    def planning_state() -> dict:
        return planner.state()

    def checked_updates(updates):
        allowed_courses={c['course_id'] for c in course.visible_courses(student)}
        prepared=[]
        for update in updates:
            if not isinstance(update,dict) or set(update)!={'tool','arguments'} or not isinstance(update['arguments'],dict):
                raise ValueError('更新格式無效。')
            tool,args=update['tool'],dict(update['arguments'])
            scoped=args.get('changes',{}) if tool=='update_task' else args
            if scoped.get('course_id') is not None and scoped['course_id'] not in allowed_courses:
                raise ValueError('無法使用此課程。')
            if tool=='import_course_task':
                if set(args)!={'assignment_id','estimated_minutes','importance','deadline'}:
                    raise ValueError('課程匯入欄位無效。')
                assignment=next((a for a in course.course_records(student,None,'assignments') if a['assignment_id']==args['assignment_id']),None)
                if not assignment:
                    raise ValueError('找不到目前學生的作業。')
                if not args['deadline']:
                    raise ValueError('請先核對公告並指定作業期限。')
                args=dict(title=assignment['title'],estimated_minutes=args['estimated_minutes'],importance=args['importance'],
                    deadline=args['deadline'],source='course',dependencies=[],course_id=assignment['course_id'],
                    assignment_id=assignment['assignment_id'],course_evidence={'assignment':assignment,
                        'announcements':course.course_records(student,assignment['course_id'],'announcements')})
                tool='add_personal_task'
            elif tool=='add_personal_task' and (args.keys() & {'assignment_id','course_evidence'}):
                raise ValueError('課程來源需透過匯入工具取得。')
            prepared.append({'tool':tool,'arguments':args})
        return prepared

    @server.tool(description='將對話中明確要求的個人資料更新一次保存；以讀取時的版本檢查，失敗不部分寫入')
    def apply_learning_updates(updates: list[dict], expected_revision: str, mutation_id: str) -> dict:
        if not expected_revision or not mutation_id:
            raise ValueError('更新需包含資料版本與操作識別碼。')
        return {'updates':planner.apply_updates(checked_updates(updates),expected_revision,mutation_id)}

    @server.tool(description='將已核對期限與工時的課程作業登錄為待辦，保留原始作業及官方公告依據')
    def import_course_task(assignment_id: str, estimated_minutes: int, importance: int, deadline: str) -> dict:
        updates=checked_updates([{'tool':'import_course_task','arguments':dict(assignment_id=assignment_id,
            estimated_minutes=estimated_minutes,importance=importance,deadline=deadline)}])
        return planner.apply_updates(updates)[0]

    @server.tool(description='保存或修改目前學生的學習目標')
    def save_learning_goal(title: str, priority: int, course_id: str | None = None, goal_id: str | None = None, active: bool = True) -> dict:
        args=dict(title=title,priority=priority,course_id=course_id,active=active)
        if goal_id:
            args['goal_id']=goal_id
        return planner.apply_updates(checked_updates([{'tool':'save_goal','arguments':args}]))[0]

    @server.tool(description='編輯任務及實際進度，剩餘工時與已投入工時由學生提供')
    def update_personal_task(task_id: str, changes: dict) -> dict:
        return planner.apply_updates(checked_updates([{'tool':'update_task','arguments':dict(task_id=task_id,changes=changes)}]))[0]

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
