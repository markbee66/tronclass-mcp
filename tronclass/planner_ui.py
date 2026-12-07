"""Personal task and availability forms backed by MCP tools."""

from datetime import datetime, time

import streamlit as st

from tronclass.database import serialize_snapshot
from tronclass.fingerprints import sha256
from tronclass.llm import ModelError
from tronclass.mcp_bridge import call_mcp
from tronclass.planning import IMPORTANCE, STATUSES
from tronclass.task_presentation import task_labels


def render_plan(plan):
    labels = plan.get('display_names') or task_labels([*plan['scheduled'], *plan['unscheduled']])
    st.write(f"已安排 {plan['total_minutes']} 分鐘，可用時段共 {plan['available_minutes']} 分鐘。")
    st.caption(plan["scope"])
    for number, task in enumerate(plan["scheduled"], 1):
        st.markdown(f"**{number}. {labels[task['task_id']]} · {task['minutes']} 分鐘**")
        for segment in task["segments"]:
            start = datetime.fromisoformat(segment["start_at"]).strftime("%H:%M")
            finish = datetime.fromisoformat(segment["end_at"]).strftime("%H:%M")
            st.write(f"{start}–{finish}")
        st.write(task["reason"])
        if task.get('partial'):
            st.caption(f"本次先做 {task['minutes']} 分鐘；照計畫執行後仍需 {task['remaining_after_plan']} 分鐘。實際進度尚未變更。")
        if task["late"]:
            st.warning("此安排預計超過任務截止時間，請確認是否仍能繳交或調整工作。")
        elif task.get('deadline_at_risk'):
            st.warning('這項工作今天截止，本次只排入部分工時，尚無法保證在期限前完成。')
    if not plan["scheduled"]:
        st.info("目前沒有可安排的任務，請確認可用時段、預估工時與前置任務。")
    if plan["unscheduled"]:
        with st.expander("本次未安排的任務"):
            st.dataframe([{"任務": labels[item['task_id']], "原因": item["reason"]} for item in plan["unscheduled"]],
                         hide_index=True, width="stretch")


def render_planner(settings, state, *, mcp_host=None):
    reference = datetime.fromisoformat(settings.reference_time)
    st.subheader("我的待辦與可用時段")
    st.caption("初始資料為模擬情境，新增內容會儲存在本機。規劃使用左側設定的情境時間。")
    labels = task_labels(state['tasks'])
    st.dataframe([{
        "任務": labels[task['task_id']], "來源": {"personal": "個人", "group": "小組", "course": "課程"}[task["source"]],
        "預估分鐘": task["estimated_minutes"], "重要性": IMPORTANCE[task["importance"]],
        "已做分鐘": task.get('completed_minutes',0), "剩餘分鐘": task.get('remaining_minutes'),
        "截止時間": task["deadline"], "狀態": STATUSES[task["status"]],
        "前置任務": "、".join(labels.get(key, '未能辨識的前置任務') for key in task["dependencies"]),
    } for task in state["tasks"]], hide_index=True, width="stretch")

    with st.expander("新增待辦"):
        with st.form("add_personal_task", clear_on_submit=True):
            title = st.text_input("待辦名稱", key="task_title")
            minutes = st.number_input("預估工時（分鐘）", min_value=1, value=45, step=5, key="task_minutes")
            importance = st.selectbox("重要性", list(IMPORTANCE), index=1, format_func=IMPORTANCE.get)
            source_labels = {"personal": "個人", "group": "小組", "course": "課程"}
            source = st.selectbox("任務來源", list(source_labels), format_func=source_labels.get)
            has_deadline = st.checkbox("設定截止時間", value=True)
            due_day = st.date_input("截止日期", value=reference.date())
            due_time = st.time_input("截止時刻", value=time(21, 0))
            dependencies = st.multiselect("前置任務", list(labels), format_func=labels.get)
            submitted = st.form_submit_button("新增待辦")
        if submitted:
            try:
                if not title.strip():
                    raise ValueError("請填寫待辦名稱。")
                deadline = datetime.combine(due_day, due_time, tzinfo=reference.tzinfo).isoformat() if has_deadline else None
                call_mcp(settings, "add_personal_task", {"title": title, "estimated_minutes": int(minutes),
                    "importance": importance, "deadline": deadline, "source": source, "dependencies": dependencies}, host=mcp_host)
                st.rerun()
            except (ModelError, ValueError) as exc:
                st.error(str(exc))

    if labels:
        with st.expander('編輯待辦與進度'):
            task_id=st.selectbox('編輯項目',list(labels),format_func=labels.get,key='progress_task')
            task=next(t for t in state['tasks'] if t['task_id']==task_id)
            with st.form('edit_task_progress'):
                title=st.text_input('任務名稱',value=task['title'],key=f'edit_title_{task_id}')
                estimate=st.number_input('原估分鐘',min_value=1,value=task['estimated_minutes'] or 1,key=f'edit_estimate_{task_id}')
                completed=st.number_input('已投入分鐘',min_value=0,value=task.get('completed_minutes',0),key=f'completed_{task_id}')
                known=st.checkbox('已確認剩餘工時',value=task.get('remaining_minutes') is not None,key=f'known_{task_id}')
                remaining=st.number_input('預估剩餘分鐘',min_value=0,value=task.get('remaining_minutes') or 0,key=f'remaining_{task_id}')
                note=st.text_input('剩餘工作說明',value=task.get('progress_note',''),key=f'progress_note_{task_id}')
                priority=st.selectbox('任務重要性',list(IMPORTANCE),index=task['importance']-1,format_func=IMPORTANCE.get,key=f'edit_priority_{task_id}')
                dependencies=st.multiselect('前置工作',list(k for k in labels if k!=task_id),default=task['dependencies'],format_func=labels.get,key=f'edit_deps_{task_id}')
                has_due=st.checkbox('保留截止時間',value=bool(task['deadline']),key=f'edit_has_due_{task_id}')
                due=datetime.fromisoformat(task['deadline']) if task['deadline'] else reference
                due_date=st.date_input('任務截止日期',value=due.date(),key=f'edit_due_day_{task_id}')
                due_time=st.time_input('任務截止時刻',value=due.time(),key=f'edit_due_time_{task_id}')
                goal_labels={g['goal_id']:g['title'] for g in state.get('goals',[])}
                linked=st.multiselect('關聯學習目標',list(goal_labels),default=task.get('goal_ids',[]),format_func=goal_labels.get,key=f'goals_{task_id}')
                save_progress=st.form_submit_button('儲存進度')
            if save_progress:
                try:
                    call_mcp(settings,'update_personal_task',{'task_id':task_id,'changes':{
                        'title':title,'estimated_minutes':int(estimate),'importance':priority,'dependencies':dependencies,
                        'deadline':datetime.combine(due_date,due_time,tzinfo=reference.tzinfo).isoformat() if has_due else None,
                        'completed_minutes':int(completed),'remaining_minutes':int(remaining) if known else None,
                        'progress_note':note,'goal_ids':linked}},host=mcp_host)
                    st.rerun()
                except ModelError as exc:
                    st.error(str(exc))
        with st.form("task_status"):
            selected_task = st.selectbox("更新任務", list(labels), format_func=labels.get)
            status = st.selectbox("任務狀態", list(STATUSES), format_func=STATUSES.get)
            update = st.form_submit_button("儲存任務狀態")
        if update:
            try:
                call_mcp(settings, "set_task_status", {"task_id": selected_task, "status": status}, host=mcp_host)
                st.rerun()
            except ModelError as exc:
                st.error(str(exc))

    st.subheader('學習目標')
    goals=state.get('goals',[])
    if goals:
        st.dataframe([{'目標':g['title'],'優先程度':IMPORTANCE[g['priority']],
                       '課程':g.get('course_id'),'啟用':g.get('active',True)} for g in goals],hide_index=True,width='stretch')
    with st.expander('新增或修改學習目標'):
        courses,_=call_mcp(settings,'courses',host=mcp_host)
        course_labels={None:'不限課程',**{c['course_id']:c['name'] for c in courses['records']}}
        goal_labels={None:'新增目標',**{g['goal_id']:g['title'] for g in goals}}
        goal_id=st.selectbox('選擇目標',list(goal_labels),format_func=goal_labels.get)
        selected=next((g for g in goals if g['goal_id']==goal_id),{})
        with st.form('save_goal'):
            goal_title=st.text_input('學習目標',value=selected.get('title',''),key=f'goal_title_{goal_id}')
            priority=st.selectbox('目標優先程度',list(IMPORTANCE),index=selected.get('priority',2)-1,format_func=IMPORTANCE.get,key=f'goal_priority_{goal_id}')
            goal_course=st.selectbox('關聯課程',list(course_labels),index=list(course_labels).index(selected.get('course_id')),format_func=course_labels.get,key=f'goal_course_{goal_id}')
            active=st.checkbox('啟用目標',value=selected.get('active',True),key=f'goal_active_{goal_id}')
            save_goal=st.form_submit_button('儲存學習目標')
        if save_goal:
            try:
                call_mcp(settings,'save_learning_goal',dict(title=goal_title,priority=priority,course_id=goal_course,goal_id=goal_id,active=active),host=mcp_host)
                st.rerun()
            except ModelError as exc:
                st.error(str(exc))

    with st.expander('將課程作業加入待辦'):
        if st.checkbox('顯示課程作業與公告'):
            work,_=call_mcp(settings,'course_work',host=mcp_host)
            candidates={a['assignment_id']:a for a in work['records'] if not a['registered_task_id']}
            if candidates:
                assignment_id=st.selectbox('課程作業',list(candidates),format_func=lambda k:f"{k} {candidates[k]['title']}")
                assignment=candidates[assignment_id]
                st.write('原始期限：'+str(assignment['due']))
                st.write('目前繳交紀錄：'+str(assignment.get('submission_record',{})))
                for notice in assignment['announcements']:
                    st.write(f"{notice['announcement_id']} · {notice['posted_at']} · {notice['title']}")
                    st.write(notice['content'])
                with st.form('import_course_work'):
                    due_day=st.date_input('核對公告後的截止日期',value=reference.date())
                    due_time=st.time_input('核對公告後的截止時刻',value=time(21,0))
                    estimate=st.number_input('個人預估工時（分鐘）',min_value=1,value=60)
                    reviewed=st.checkbox('已核對最新公告的期限與繳交方式')
                    import_work=st.form_submit_button('登錄課程待辦')
                if import_work:
                    if not reviewed:
                        st.error('請先核對公告與期限。')
                    else:
                        try:
                            call_mcp(settings,'import_course_task',dict(assignment_id=assignment_id,estimated_minutes=int(estimate),importance=2,
                                deadline=datetime.combine(due_day,due_time,tzinfo=reference.tzinfo).isoformat()),host=mcp_host)
                            st.rerun()
                        except ModelError as exc:
                            st.error(str(exc))
            else:
                st.info('目前沒有尚未登錄的課程作業。')

    st.subheader("可用時段")
    st.dataframe([{"開始": item["start_at"], "結束": item["end_at"]} for item in state["availability"]],
                 hide_index=True, width="stretch")
    with st.form("add_availability"):
        slot_day = st.date_input("可用日期", value=reference.date())
        begin = st.time_input("開始時刻", value=time(18, 0))
        finish = st.time_input("結束時刻", value=time(20, 0))
        add_slot = st.form_submit_button("新增可用時段")
    if add_slot:
        try:
            if finish <= begin:
                raise ValueError("結束時間需晚於開始時間。")
            call_mcp(settings, "add_availability", {
                "start_at": datetime.combine(slot_day, begin, tzinfo=reference.tzinfo).isoformat(),
                "end_at": datetime.combine(slot_day, finish, tzinfo=reference.tzinfo).isoformat()}, host=mcp_host)
            st.rerun()
        except (ModelError, ValueError) as exc:
            st.error(str(exc))
    if state["availability"]:
        slot_labels = {slot["slot_id"]: f"{slot['start_at']} – {slot['end_at']}" for slot in state["availability"]}
        remove = st.selectbox("移除時段", list(slot_labels), format_func=slot_labels.get)
        if st.button("移除選取時段"):
            try:
                call_mcp(settings, "remove_availability", {"slot_id": remove}, host=mcp_host)
                st.rerun()
            except ModelError as exc:
                st.error(str(exc))

    st.subheader("任務排序")
    day = st.date_input("規劃日期", value=reference.date())
    budget = int(st.number_input("本次可用分鐘", min_value=1, value=120, step=15))
    revision = sha256(serialize_snapshot({"state": state, "day": day.isoformat(), "budget": budget,
                                         "reference_time": settings.reference_time}))
    if st.button("產生任務排序"):
        try:
            plan, meta = call_mcp(settings, "task_plan", {"date": day.isoformat(), "time_budget_minutes": budget}, host=mcp_host)
            st.session_state.daily_plan = {"revision": revision, "plan": plan, "mcp": meta}
        except ModelError as exc:
            st.error(str(exc))
    saved = st.session_state.get("daily_plan")
    if saved and saved["revision"] == revision:
        render_plan(saved["plan"])
        with st.expander("MCP 執行紀錄"):
            st.json(saved["mcp"])
