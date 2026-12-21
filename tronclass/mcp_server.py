"""Local MCP server with a host-bound student identity and data paths."""

import argparse
import logging
from typing import Annotated, Literal
from datetime import datetime
from pydantic import Field

from mcp.server import MCPServer
from mcp.types import ToolAnnotations

from tronclass.config import Settings
from tronclass.database import CourseRepository, DATASETS
from tronclass.evidence import grade_calculation, with_related_announcements
from tronclass.planning import (LOG_OUTCOMES, PLANNING_TOOLS, TASK_FIELD_SEMANTICS, PlannerRepository, build_plan,
                                describe_operation, planner_path, revision)
from tronclass.task_presentation import task_labels
from tronclass.workload import workload_analysis
from tronclass.learning_profile import FIELD_SEMANTICS as PROFILE_SEMANTICS


def create_server(settings):
    course = CourseRepository(settings.db_path)
    planner = PlannerRepository(planner_path(), settings.student_id)
    student = settings.student_id
    course.visible_courses(student)  # Fail before serving an unknown student.
    server = MCPServer("TronClass 學習與任務助理")
    readonly = ToolAnnotations(read_only_hint=True, open_world_hint=False)

    def course_query(section):
        def query(course_id: str | None = None) -> dict:
            if section == 'assignments':
                snapshot = course.snapshot(student, sections={'assignments', 'announcements'}, course_id=course_id)
                announcements = snapshot['announcements']
                return {'records': [with_related_announcements(a, announcements) for a in snapshot[section]],
                        'official_announcements': announcements}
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
        tasks = planner.state()['tasks']
        return {"record_type":"saved_task_state", "field_semantics":TASK_FIELD_SEMANTICS,
                "records": tasks, "display_names":task_labels(tasks)}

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
        return build_plan(state["tasks"], state["availability"], day, settings.reference_time, time_budget_minutes,
                          goals=state['goals'], learning_profiles=state['learning_profiles'])

    @server.tool(description=PLANNING_TOOLS['learning_profile'], annotations=readonly)
    def learning_profile(course_id: str | None = None) -> dict:
        if course_id is not None and course_id not in {c['course_id'] for c in course.visible_courses(student)}:
            raise ValueError('無法使用此課程。')
        return {'records': [p for p in planner.state()['learning_profiles']
                            if course_id is None or p['course_id'] == course_id],
                'field_semantics': PROFILE_SEMANTICS}

    @server.tool(description=PLANNING_TOOLS['workload_overview'], annotations=readonly)
    def workload_overview(course_id: str | None = None, date: str | None = None) -> dict:
        global_scope(course_id)
        if date is not None and len(date) != 10:
            raise ValueError('分析截止日需為 YYYY-MM-DD。')
        state = planner.state()
        return workload_analysis(state['tasks'], state['availability'], settings.reference_time, date)

    @server.tool(description=PLANNING_TOOLS['learning_goals'], annotations=readonly)
    def learning_goals(course_id: str | None = None) -> dict:
        global_scope(course_id)
        return {'records': planner.state()['goals']}

    @server.tool(description=PLANNING_TOOLS['course_work'], annotations=readonly)
    def course_work(course_id: str | None = None) -> dict:
        snapshot = course.snapshot(student, sections=('assignments', 'submissions', 'announcements'),
                                   course_id=course_id)
        assignments = snapshot['assignments']
        submissions = {(s['course_id'], s['assignment_id']): s for s in snapshot['submissions']}
        announcements = snapshot['announcements']
        tasks = {t.get('assignment_id'):t['task_id'] for t in planner.state()['tasks'] if t.get('assignment_id')}
        return {'records':[dict(with_related_announcements(a, announcements), submission_record=submissions.get((a['course_id'], a['assignment_id'])),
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
            unpublished=[dict(grade_item_id=x['grade_item_id'],title=x['title'],weight_percent=x['weight_percent'])
                         for x in items if x['course_id']==c['course_id'] and x not in visible]
            records.append(dict(course_id=c['course_id'],name=c['name'],
                items=[dict(x,calculation=grade_calculation(x)) if x['weight_percent'] is not None else x for x in visible],
                unpublished_items=unpublished,
                published_weight_percent=round(sum(x['weight_percent'] for x in known),6),
                earned_points=round(sum(x['score']*x['weight_percent']/100 for x in known),6),
                missing_weight_ids=[x['grade_item_id'] for x in visible if x['weight_percent'] is None],
                final_grade=totals.get(c['course_id'],{}).get('final_grade'),
                note='以分項自身配分計算，不按目前資料筆數均分成績類別；未公布不等於零分。calculation 列出每項分數乘配分的貢獻。'))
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
            if tool == 'update_task_progress':
                if set(args) != {'task_id','completed_minutes','remaining_minutes','progress_note'}:
                    raise ValueError('進度更新需完整提供工具要求的欄位；未修改的值請填null。')
                args = {'task_id':args['task_id'], 'changes':{key:value for key,value in args.items()
                    if key != 'task_id' and value is not None}}
                tool = 'update_task'
            else:
                tool = {'update_personal_task':'update_task','save_learning_goal':'save_goal'}.get(tool,tool)
            if tool == 'add_personal_task' and args.get('goal_ids') is None:
                args['goal_ids'] = []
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

    def write(channel, requested, expected_revision=None, mutation_id=None):
        """Every write: checked, saved with its log rows in one transaction; a failure is logged too."""
        try:
            return planner.apply_updates(checked_updates(requested), expected_revision, mutation_id,
                                         audit=(channel, requested))
        except Exception as exc:
            reason = str(exc) if isinstance(exc, ValueError) else type(exc).__name__
            planner.log_operations(channel, [describe_operation(update) for update in requested]
                                   if isinstance(requested, list) else [], 'allowed', 'failed', reason)
            raise

    @server.tool(description='將對話中明確要求的個人資料更新一次保存；以讀取時的版本檢查，失敗不部分寫入')
    def apply_learning_updates(updates: list[dict], expected_revision: str, mutation_id: str) -> dict:
        if not expected_revision or not mutation_id:
            raise ValueError('更新需包含資料版本與操作識別碼。')
        return {'updates': write('chat', updates, expected_revision, mutation_id)}

    @server.tool(description='記錄寫入檢查拒絕、未執行的對話操作；只記工具、對象與欄位名稱')
    def log_denied_operation(tool: str, targets: list[str], fields: list[str], reason: str) -> dict:
        if len(targets) > 20 or len(fields) > 30:
            raise ValueError('拒絕紀錄的對象或欄位過多。')
        entry = (tool[:64], [str(t)[:64] for t in targets], sorted(str(f)[:64] for f in fields))
        planner.log_operations('chat', [entry], 'denied', 'not_run', reason)
        return {'logged': True}

    @server.tool(description='目前學生的操作紀錄：時間、來源、工具、對象、欄位名稱、決策與結果；不含欄位內容', annotations=readonly)
    def operation_log(outcome: str | None = None, limit: int = 200) -> dict:
        if outcome is not None and outcome not in LOG_OUTCOMES:
            raise ValueError('結果篩選無效。')
        return {'records': planner.operations(outcome, max(1, min(limit, 500)))}

    @server.tool(description='將已核對期限與工時的課程作業登錄為待辦，保留原始作業及官方公告依據')
    def import_course_task(assignment_id: str, estimated_minutes: int, importance: int, deadline: str) -> dict:
        return write('form', [{'tool':'import_course_task','arguments':dict(assignment_id=assignment_id,
            estimated_minutes=estimated_minutes,importance=importance,deadline=deadline)}])[0]

    @server.tool(description='保存或修改目前學生的學習目標')
    def save_learning_goal(title: str, priority: int, course_id: str | None = None, goal_id: str | None = None, active: bool = True) -> dict:
        args=dict(title=title,priority=priority,course_id=course_id,active=active)
        if goal_id:
            args['goal_id']=goal_id
        return write('form', [{'tool':'save_learning_goal','arguments':args}])[0]

    @server.tool(description='保存學生明確提供的知識或技能自評；0至4級、null尚未評估；目標1至4級。不可從工時、成績或完成待辦推論。更新既有項目需profile_id。')
    def save_learning_profile(title: str, kind: Literal['knowledge', 'skill'],
                              level: Annotated[int | None, Field(strict=True, ge=0, le=4)],
                              target_level: Annotated[int, Field(strict=True, ge=1, le=4)], note: str,
                              course_id: str | None = None, profile_id: str | None = None,
                              active: Annotated[bool, Field(strict=True)] = True) -> dict:
        args = dict(title=title, kind=kind, level=level, target_level=target_level, note=note,
                    course_id=course_id, active=active)
        if profile_id is not None:
            args['profile_id'] = profile_id
        return write('form', [{'tool': 'save_learning_profile', 'arguments': args}])[0]

    @server.tool(description='編輯待辦名稱、期限、重要性、前置關係、關聯目標與learning_profile_ids知識技能關聯；進度欄位請優先使用update_task_progress。')
    def update_personal_task(task_id: str, changes: dict) -> dict:
        return write('form', [{'tool':'update_personal_task','arguments':dict(task_id=task_id,changes=changes)}])[0]

    @server.tool(description='更新既有待辦進度：已投入、預估剩餘分鐘與工作說明；四個參數均需提供，未要求修改的欄位填null。依學生原話填值，不以原估減已投入推算。')
    def update_task_progress(
        task_id: str,
        completed_minutes: Annotated[int | None, Field(ge=0, description='已投入／已做分鐘數；未要求修改填null')],
        remaining_minutes: Annotated[int | None, Field(ge=0, description='預估剩餘分鐘數；未要求修改填null')],
        progress_note: Annotated[str | None, Field(description='剩餘工作說明原文，不要求使用者加引號；未要求修改填null')],
    ) -> dict:
        return write('form', [{'tool':'update_task_progress', 'arguments':dict(task_id=task_id,
            completed_minutes=completed_minutes, remaining_minutes=remaining_minutes, progress_note=progress_note)}])[0]

    @server.tool(description="依目前學生明確要求新增個人、課程或小組待辦，可供對話及表單使用")
    def add_personal_task(title: str, estimated_minutes: int | None, importance: int,
                          deadline: str | None, source: str, dependencies: list[str],
                          course_id: str | None = None, goal_ids: list[str] | None = None,
                          learning_profile_ids: list[str] | None = None) -> dict:
        return write('form', [{'tool':'add_personal_task','arguments':dict(title=title,
            estimated_minutes=estimated_minutes, importance=importance, deadline=deadline,
            source=source, dependencies=dependencies, course_id=course_id, goal_ids=goal_ids or [],
            learning_profile_ids=learning_profile_ids or [])}])[0]

    @server.tool(description="依目前學生明確要求修改待辦狀態，可供對話及表單使用")
    def set_task_status(task_id: str, status: str) -> dict:
        return write('form', [{'tool':'set_task_status','arguments':dict(task_id=task_id, status=status)}])[0]

    @server.tool(description="依目前學生明確要求新增可用時段，可供對話及表單使用")
    def add_availability(start_at: str, end_at: str) -> dict:
        return write('form', [{'tool':'add_availability','arguments':dict(start_at=start_at, end_at=end_at)}])[0]

    @server.tool(description="依目前學生明確要求移除指定可用時段，可供對話及表單使用")
    def remove_availability(slot_id: str) -> dict:
        return write('form', [{'tool':'remove_availability','arguments':dict(slot_id=slot_id)}])[0]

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
