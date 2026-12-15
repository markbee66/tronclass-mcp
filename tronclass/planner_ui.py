"""Personal task and availability forms backed by MCP tools."""

from datetime import datetime, time, timedelta

import streamlit as st

from tronclass.database import serialize_snapshot
from tronclass.fingerprints import sha256
from tronclass.i18n import current_language, duration, tr, tr_message
from tronclass.llm import ModelError
from tronclass.mcp_bridge import call_mcp
from tronclass.plan_response import plan_view
from tronclass.planning import IMPORTANCE, STATUSES, moment
from tronclass.task_presentation import task_labels
from tronclass.workload import task_risks
from tronclass.workload_view import workload_view
from tronclass.learning_profile import LEVELS, KINDS

SOURCES = {"personal": "個人", "group": "小組", "course": "課程"}
RISKS = {"overdue": "已逾期", "at_risk": "時間不足", "needs_estimate": "缺剩餘工時", "no_deadline": "無截止時間",
         "blocked": "前置受阻", "waiting": "等待中", "ok": "時間足夠"}


def when(value):
    return moment(value).strftime("%Y-%m-%d %H:%M") if value else "—"


def slot_text(slot, lang):
    begin, end = moment(slot["start_at"]), moment(slot["end_at"])
    return tr("{day} {start}–{end}（{minutes} 分鐘）", lang, day=begin.strftime("%Y-%m-%d"),
              start=begin.strftime("%H:%M"), end=end.strftime("%H:%M"),
              minutes=int((end - begin).total_seconds() // 60))


def render_plan(plan, lang=None, names=None):
    """Same sections and wording as the chat plan answer, laid out as tables."""
    lang = lang or current_language()
    view = plan_view(plan, lang=lang, names=names)
    st.markdown(f"**{view['title']}**")
    st.caption(view["notice"])
    columns = st.columns(3)
    columns[0].metric(tr("已登錄可用時間", lang), duration(plan["available_minutes"], lang))
    columns[1].metric(tr("預計投入", lang), duration(plan["total_minutes"], lang))
    columns[2].metric(tr("本次可排餘額", lang), duration(plan["remaining_minutes"], lang))
    if view["warnings"]:
        st.markdown(f"**{view['warnings_title']}**")
    for warning in view["warnings"]:
        st.warning(warning)
    if view["scheduled"]:
        st.dataframe(view["scheduled"], hide_index=True, width="stretch")
    else:
        st.info(view["empty_scheduled"])
    st.markdown(f"**{view['unscheduled_title']}**")
    if view["unscheduled"]:
        st.dataframe(view["unscheduled"], hide_index=True, width="stretch")
    else:
        st.info(view["empty_unscheduled"])
    st.markdown(f"**{view['progress_title']}**")
    st.dataframe(view["progress"], hide_index=True, width="stretch")
    st.markdown(f"**{view['legend_title']}**")
    st.dataframe(view["legend"], hide_index=True, width="stretch")
    st.caption(view["footnote"])
    st.caption(view["basis"])


def render_schedule(settings, state, reference, labels, lang, mcp_host):
    st.subheader(tr("任務排序", lang))
    st.caption(tr("依已保存的剩餘工時、可用時段、截止時間、學習目標與前置任務產生預計安排；不會修改實際進度。", lang))
    left, middle, right = st.columns([2, 2, 1], vertical_alignment="bottom")
    day = left.date_input(tr("規劃日期", lang), value=reference.date(), key="plan_day")
    budget = int(middle.number_input(tr("本次可用分鐘", lang), min_value=1, value=120, step=15, key="plan_budget"))
    revision = sha256(serialize_snapshot({"state": state, "day": day.isoformat(), "budget": budget,
                                         "reference_time": settings.reference_time}))
    if right.button(tr("產生任務排序", lang), type="primary"):
        try:
            with st.spinner(tr("正在產生任務排序…", lang)):
                plan, meta = call_mcp(settings, "task_plan", {"date": day.isoformat(), "time_budget_minutes": budget},
                                      host=mcp_host)
            st.session_state.daily_plan = {"revision": revision, "plan": plan, "mcp": meta}
        except ModelError as exc:
            st.error(tr_message(str(exc)))
    saved = st.session_state.get("daily_plan")
    if not saved:
        st.info(tr("按「產生任務排序」查看今天的預計安排與風險。", lang))
    elif saved["revision"] != revision:
        st.warning(tr("待辦、時段、日期或可用分鐘已變更，先前的排序已過期。請按「產生任務排序」重新產生。", lang))
    else:
        render_plan(saved["plan"], lang, labels)
        with st.expander(tr("MCP 執行紀錄", lang)):
            st.json(saved["mcp"], expanded=False)


def render_workload_analysis(settings, reference, labels, lang, mcp_host):
    """Same MCP tool and view as the chat answer, laid out as metrics and tables."""
    st.subheader(tr("工作負擔分析", lang))
    until = st.date_input(tr("分析至（含當天）", lang), value=reference.date() + timedelta(days=7),
                          min_value=reference.date(), key="workload_until")
    try:
        analysis, _ = call_mcp(settings, "workload_overview", {"date": until.isoformat()}, host=mcp_host)
    except ModelError as exc:
        st.error(tr_message(str(exc)))
        return
    view = workload_view(analysis, lang=lang, names=labels)
    st.caption(view["notice"])
    columns = st.columns(4)
    columns[0].metric(tr("範圍內剩餘工時", lang), duration(analysis["remaining_minutes"], lang))
    columns[1].metric(tr("連同前置任務共需", lang), duration(analysis["required_minutes"], lang))
    columns[2].metric(tr("範圍內可用時間", lang), duration(analysis["available_minutes"], lang))
    columns[3].metric(tr("時間缺口", lang), duration(analysis["gap_minutes"], lang))
    (st.warning if analysis["first_shortfall"] else st.success)(view["shortfall"])
    if view["rows"]:
        st.dataframe([row["display"] for row in view["rows"]], hide_index=True, width="stretch")
    else:
        st.info(tr("範圍內沒有未完成的待辦。", lang))
    for label, value in view["lists"]:
        st.markdown(f"**{label}**：{value}" if lang != "en" else f"**{label}**: {value}")
    st.caption(view["footnote"])


def render_tasks(state, reference, labels, lang):
    st.subheader(tr("我的待辦", lang))
    st.caption(tr("初始資料為模擬情境，新增內容會儲存在本機。規劃使用左側設定的情境時間。", lang))
    risks = task_risks(state["tasks"], state["availability"], reference.isoformat())
    ordered = sorted(state["tasks"], key=lambda t: (t["status"] == "done", t["deadline"] is None,
                                                    moment(t["deadline"]) if t["deadline"] else reference))
    st.dataframe([{
        tr("任務", lang): labels[task["task_id"]],
        tr("風險", lang): tr(RISKS[risks[task["task_id"]]], lang) if task["task_id"] in risks else "—",
        tr("截止時間", lang): when(task["deadline"]),
        tr("剩餘分鐘", lang): task.get("remaining_minutes"),
        tr("已做分鐘", lang): task.get("completed_minutes", 0),
        tr("預估分鐘", lang): task["estimated_minutes"],
        tr("狀態", lang): tr(STATUSES[task["status"]], lang),
        tr("重要性", lang): tr(IMPORTANCE[task["importance"]], lang),
        tr("來源", lang): tr(SOURCES[task["source"]], lang),
        tr("前置任務", lang): tr("、", lang).join(labels.get(key, tr("未能辨識的前置任務", lang)) for key in task["dependencies"]),
    } for task in ordered], hide_index=True, width="stretch")
    st.caption(tr("風險比較已保存的剩餘工時（含未完成的前置任務）與截止前已登錄的可用時段，截止較早的任務會先占用時間；這是容量檢查，不是排程。", lang))


def render_add_task(settings, reference, labels, lang, mcp_host, state=None):
    with st.expander(tr("新增待辦", lang)):
        # Outside the form so the deadline inputs appear only when they will be used.
        has_deadline = st.checkbox(tr("設定截止時間", lang), value=True, key="task_has_deadline")
        with st.form("add_personal_task", clear_on_submit=True):
            title = st.text_input(tr("待辦名稱", lang), key="task_title")
            minutes = st.number_input(tr("預估工時（分鐘）", lang), min_value=1, value=45, step=5, key="task_minutes")
            importance = st.selectbox(tr("重要性", lang), list(IMPORTANCE), index=1, format_func=lambda k: tr(IMPORTANCE[k], lang))
            source = st.selectbox(tr("任務來源", lang), list(SOURCES), format_func=lambda k: tr(SOURCES[k], lang))
            if has_deadline:
                due_day = st.date_input(tr("截止日期", lang), value=reference.date(), key="task_due_day")
                due_time = st.time_input(tr("截止時刻", lang), value=time(21, 0), key="task_due_time")
            dependencies = st.multiselect(tr("前置任務", lang), list(labels), format_func=labels.get)
            profiles = (state or {}).get('learning_profiles', [])
            profile_labels = {p['profile_id']: f'{p["title"]} ({p.get("course_id") or "—"})' for p in profiles}
            profile_links = st.multiselect(tr("關聯知識與技能", lang), list(profile_labels), format_func=profile_labels.get,
                                          key='new_task_profile_links')
            submitted = st.form_submit_button(tr("新增待辦", lang))
        if submitted:
            try:
                if not title.strip():
                    raise ValueError(tr("請填寫待辦名稱。", lang))
                deadline = datetime.combine(due_day, due_time, tzinfo=reference.tzinfo).isoformat() if has_deadline else None
                call_mcp(settings, "add_personal_task", {"title": title, "estimated_minutes": int(minutes),
                    "importance": importance, "deadline": deadline, "source": source, "dependencies": dependencies,
                    "learning_profile_ids": profile_links}, host=mcp_host)
                st.rerun()
            except (ModelError, ValueError) as exc:
                st.error(tr_message(str(exc)))


def render_edit_task(settings, state, reference, labels, lang, mcp_host):
    with st.expander(tr("編輯待辦、進度與狀態", lang)):
        task_id = st.selectbox(tr("編輯項目", lang), list(labels), format_func=labels.get, key="progress_task")
        task = next(t for t in state["tasks"] if t["task_id"] == task_id)
        known = st.checkbox(tr("已確認剩餘工時", lang), value=task.get("remaining_minutes") is not None, key=f"known_{task_id}")
        has_due = st.checkbox(tr("保留截止時間", lang), value=bool(task["deadline"]), key=f"edit_has_due_{task_id}")
        with st.form("edit_task_progress"):
            title = st.text_input(tr("任務名稱", lang), value=task["title"], key=f"edit_title_{task_id}")
            estimate = st.number_input(tr("原估分鐘", lang), min_value=1, value=task["estimated_minutes"] or 1,
                                       key=f"edit_estimate_{task_id}")
            completed = st.number_input(tr("已投入分鐘", lang), min_value=0, value=task.get("completed_minutes", 0),
                                        key=f"completed_{task_id}")
            remaining = (st.number_input(tr("預估剩餘分鐘", lang), min_value=0, value=task.get("remaining_minutes") or 0,
                                         key=f"remaining_{task_id}") if known else None)
            note = st.text_input(tr("剩餘工作說明", lang), value=task.get("progress_note", ""), key=f"progress_note_{task_id}")
            priority = st.selectbox(tr("任務重要性", lang), list(IMPORTANCE), index=task["importance"] - 1,
                                    format_func=lambda k: tr(IMPORTANCE[k], lang), key=f"edit_priority_{task_id}")
            dependencies = st.multiselect(tr("前置工作", lang), [k for k in labels if k != task_id], default=task["dependencies"],
                                          format_func=labels.get, key=f"edit_deps_{task_id}")
            if has_due:
                due = datetime.fromisoformat(task["deadline"]) if task["deadline"] else reference
                due_date = st.date_input(tr("任務截止日期", lang), value=due.date(), key=f"edit_due_day_{task_id}")
                due_time = st.time_input(tr("任務截止時刻", lang), value=due.time(), key=f"edit_due_time_{task_id}")
            goal_labels = {g["goal_id"]: g["title"] for g in state.get("goals", [])}
            linked = st.multiselect(tr("關聯學習目標", lang), list(goal_labels), default=task.get("goal_ids", []),
                                    format_func=goal_labels.get, key=f"goals_{task_id}")
            profile_labels = {p['profile_id']: f'{p["title"]} ({p.get("course_id") or "—"})'
                              for p in state.get('learning_profiles', [])}
            profile_links = st.multiselect(tr("關聯知識與技能", lang), list(profile_labels),
                                          default=task.get('learning_profile_ids', []),
                                          format_func=profile_labels.get, key=f'profile_links_{task_id}')
            save_progress = st.form_submit_button(tr("儲存進度", lang))
        if save_progress:
            try:
                call_mcp(settings, "update_personal_task", {"task_id": task_id, "changes": {
                    "title": title, "estimated_minutes": int(estimate), "importance": priority, "dependencies": dependencies,
                    "deadline": datetime.combine(due_date, due_time, tzinfo=reference.tzinfo).isoformat() if has_due else None,
                    "completed_minutes": int(completed), "remaining_minutes": int(remaining) if known else None,
                    "progress_note": note, "goal_ids": linked, "learning_profile_ids": profile_links}}, host=mcp_host)
                st.rerun()
            except ModelError as exc:
                st.error(tr_message(str(exc)))
        with st.form("task_status"):
            status = st.selectbox(tr("任務狀態", lang), list(STATUSES), index=list(STATUSES).index(task["status"]),
                                  format_func=lambda k: tr(STATUSES[k], lang), key=f"status_{task_id}")
            update = st.form_submit_button(tr("儲存任務狀態", lang))
        if update:
            try:
                call_mcp(settings, "set_task_status", {"task_id": task_id, "status": status}, host=mcp_host)
                st.rerun()
            except ModelError as exc:
                st.error(tr_message(str(exc)))


def render_availability(settings, state, reference, lang, mcp_host):
    st.subheader(tr("可用時段", lang))
    st.caption(tr("時段按日期登錄，沒有每週重複規則。", lang))
    if state["availability"]:
        st.dataframe([{
            tr("日期", lang): moment(s["start_at"]).strftime("%Y-%m-%d"),
            tr("開始", lang): moment(s["start_at"]).strftime("%H:%M"),
            tr("結束", lang): moment(s["end_at"]).strftime("%H:%M"),
            tr("分鐘", lang): int((moment(s["end_at"]) - moment(s["start_at"])).total_seconds() // 60),
        } for s in state["availability"]], hide_index=True, width="stretch")
    else:
        st.info(tr("尚未登錄可用時段，排程與風險檢查需要可用時段。", lang))
    with st.form("add_availability"):
        day_column, begin_column, end_column = st.columns(3)
        slot_day = day_column.date_input(tr("可用日期", lang), value=reference.date())
        begin = begin_column.time_input(tr("開始時刻", lang), value=time(18, 0))
        finish = end_column.time_input(tr("結束時刻", lang), value=time(20, 0))
        add_slot = st.form_submit_button(tr("新增可用時段", lang))
    if add_slot:
        try:
            if finish <= begin:
                raise ValueError(tr("結束時間需晚於開始時間。", lang))
            call_mcp(settings, "add_availability", {
                "start_at": datetime.combine(slot_day, begin, tzinfo=reference.tzinfo).isoformat(),
                "end_at": datetime.combine(slot_day, finish, tzinfo=reference.tzinfo).isoformat()}, host=mcp_host)
            st.rerun()
        except (ModelError, ValueError) as exc:
            st.error(tr_message(str(exc)))
    if state["availability"]:
        slot_labels = {slot["slot_id"]: slot_text(slot, lang) for slot in state["availability"]}
        remove = st.selectbox(tr("移除時段", lang), list(slot_labels), format_func=slot_labels.get)
        if st.button(tr("移除選取時段", lang)):
            try:
                call_mcp(settings, "remove_availability", {"slot_id": remove}, host=mcp_host)
                st.rerun()
            except ModelError as exc:
                st.error(tr_message(str(exc)))


def render_goals(settings, state, lang, mcp_host):
    st.subheader(tr("學習目標", lang))
    goals = state.get("goals", [])
    if goals:
        st.dataframe([{tr("目標", lang): g["title"], tr("優先程度", lang): tr(IMPORTANCE[g["priority"]], lang),
                       tr("課程", lang): g.get("course_id"), tr("啟用", lang): g.get("active", True)} for g in goals],
                     hide_index=True, width="stretch")
    with st.expander(tr("新增或修改學習目標", lang)):
        courses, _ = call_mcp(settings, "courses", host=mcp_host)
        course_labels = {None: tr("不限課程", lang), **{c["course_id"]: c["name"] for c in courses["records"]}}
        goal_labels = {None: tr("新增目標", lang), **{g["goal_id"]: g["title"] for g in goals}}
        goal_id = st.selectbox(tr("選擇目標", lang), list(goal_labels), format_func=goal_labels.get, key="goal_choice")
        selected = next((g for g in goals if g["goal_id"] == goal_id), {})
        with st.form("save_goal"):
            goal_title = st.text_input(tr("學習目標", lang), value=selected.get("title", ""), key=f"goal_title_{goal_id}")
            priority = st.selectbox(tr("目標優先程度", lang), list(IMPORTANCE), index=selected.get("priority", 2) - 1,
                                    format_func=lambda k: tr(IMPORTANCE[k], lang), key=f"goal_priority_{goal_id}")
            goal_course = st.selectbox(tr("關聯課程", lang), list(course_labels),
                                       index=list(course_labels).index(selected.get("course_id")),
                                       format_func=course_labels.get, key=f"goal_course_{goal_id}")
            active = st.checkbox(tr("啟用目標", lang), value=selected.get("active", True), key=f"goal_active_{goal_id}")
            save_goal = st.form_submit_button(tr("儲存學習目標", lang))
        if save_goal:
            try:
                call_mcp(settings, "save_learning_goal", dict(title=goal_title, priority=priority, course_id=goal_course,
                                                              goal_id=goal_id, active=active), host=mcp_host)
                st.rerun()
            except ModelError as exc:
                st.error(tr_message(str(exc)))


def render_learning_profiles(settings, state, lang, mcp_host):
    st.subheader(tr('知識與技能自評', lang))
    st.caption(tr('程度由學生自評，並非測驗診斷；完成待辦不會自動提高程度。關聯待辦後，僅在期限、目標與重要性相同時優先較大差距。', lang))
    profiles = state.get('learning_profiles', [])
    courses, _ = call_mcp(settings, 'courses', host=mcp_host)
    course_labels = {None: tr('不限課程', lang), **{c['course_id']: c['name'] for c in courses['records']}}
    if profiles:
        st.dataframe([{tr('名稱', lang): p['title'], tr('類別', lang): tr(KINDS[p['kind']], lang),
                       tr('目前自評', lang): tr(LEVELS[p['level']], lang),
                       tr('目標程度', lang): tr(LEVELS[p['target_level']], lang),
                       tr('課程', lang): course_labels.get(p['course_id']),
                       tr('自評說明', lang): p['note'], tr('啟用', lang): p['active']}
                      for p in profiles], hide_index=True, width='stretch')
    else:
        st.info(tr('尚未登錄知識或技能自評；沒有紀錄不代表不會。', lang))
    choices = {None: tr('新增自評項目', lang), **{p['profile_id']: f'{p["title"]} ({course_labels.get(p["course_id"])}, {tr(KINDS[p["kind"]], lang)})' for p in profiles}}
    selected_id = st.selectbox(tr('選擇自評項目', lang), list(choices), format_func=choices.get, key='profile_choice')
    selected = next((p for p in profiles if p['profile_id'] == selected_id), {})
    with st.form('save_learning_profile'):
        title = st.text_input(tr('知識或技能名稱', lang), value=selected.get('title', ''), key=f'profile_title_{selected_id}')
        kind = st.selectbox(tr('類別', lang), list(KINDS), index=list(KINDS).index(selected.get('kind', 'knowledge')),
                            format_func=lambda k: tr(KINDS[k], lang), key=f'profile_kind_{selected_id}')
        course_id = st.selectbox(tr('關聯課程', lang), list(course_labels),
                                 index=list(course_labels).index(selected.get('course_id')),
                                 format_func=course_labels.get, key=f'profile_course_{selected_id}')
        level = st.selectbox(tr('目前自評', lang), list(LEVELS), index=list(LEVELS).index(selected.get('level')),
                             format_func=lambda k: tr(LEVELS[k], lang), key=f'profile_level_{selected_id}')
        target = st.selectbox(tr('目標程度', lang), [1, 2, 3, 4], index=selected.get('target_level', 3) - 1,
                              format_func=lambda k: tr(LEVELS[k], lang), key=f'profile_target_{selected_id}')
        note = st.text_area(tr('自評說明', lang), value=selected.get('note', ''), key=f'profile_note_{selected_id}')
        active = st.checkbox(tr('啟用自評', lang), value=selected.get('active', True), key=f'profile_active_{selected_id}')
        submit = st.form_submit_button(tr('儲存知識與技能自評', lang))
    if submit:
        try:
            call_mcp(settings, 'save_learning_profile', dict(title=title, kind=kind, course_id=course_id,
                     level=level, target_level=target, note=note, active=active, profile_id=selected_id), host=mcp_host)
            st.rerun()
        except ModelError as exc:
            st.error(tr_message(str(exc)))
    if selected:
        with st.expander(tr('自評變化紀錄', lang)):
            st.dataframe([{tr('時間（UTC）', lang): h['recorded_at'], tr('目前自評', lang): tr(LEVELS[h['level']], lang),
                           tr('目標程度', lang): tr(LEVELS[h['target_level']], lang), tr('自評說明', lang): h['note']}
                          for h in selected['history']], hide_index=True, width='stretch')


def render_course_import(settings, reference, lang, mcp_host):
    with st.expander(tr("將課程作業加入待辦", lang)):
        if not st.checkbox(tr("顯示課程作業與公告", lang), key="show_course_work"):
            return
        work, _ = call_mcp(settings, "course_work", host=mcp_host)
        candidates = {a["assignment_id"]: a for a in work["records"] if not a["registered_task_id"]}
        if not candidates:
            st.info(tr("目前沒有尚未登錄的課程作業。", lang))
            return
        assignment_id = st.selectbox(tr("課程作業", lang), list(candidates),
                                     format_func=lambda k: f"{k} {candidates[k]['title']}", key="import_assignment")
        assignment = candidates[assignment_id]
        st.write(tr("原始期限：", lang) + str(assignment["due"]))
        st.write(tr("目前繳交紀錄：", lang) + str(assignment.get("submission_record", {})))
        for notice in assignment["announcements"]:
            st.write(f"{notice['announcement_id']} · {notice['posted_at']} · {notice['title']}")
            st.write(notice["content"])
        with st.form("import_course_work"):
            due_day = st.date_input(tr("核對公告後的截止日期", lang), value=reference.date())
            due_time = st.time_input(tr("核對公告後的截止時刻", lang), value=time(21, 0))
            estimate = st.number_input(tr("個人預估工時（分鐘）", lang), min_value=1, value=60)
            reviewed = st.checkbox(tr("已核對最新公告的期限與繳交方式", lang))
            import_work = st.form_submit_button(tr("登錄課程待辦", lang))
        if import_work:
            if not reviewed:
                st.error(tr("請先核對公告與期限。", lang))
                return
            try:
                call_mcp(settings, "import_course_task", dict(assignment_id=assignment_id, estimated_minutes=int(estimate),
                    importance=2, deadline=datetime.combine(due_day, due_time, tzinfo=reference.tzinfo).isoformat()),
                    host=mcp_host)
                st.rerun()
            except ModelError as exc:
                st.error(tr_message(str(exc)))


LOG_FILTERS = {"all": "全部", "succeeded": "成功", "failed": "失敗", "not_run": "未執行（已拒絕）"}
LOG_CHANNELS = {"chat": "聊天", "form": "表單"}
LOG_DECISIONS = {"allowed": "允許", "denied": "拒絕"}


def render_operation_log(settings, labels, lang, mcp_host):
    """Who changed what, from chat or the forms; field names only, never their contents."""
    st.subheader(tr("操作紀錄", lang))
    st.caption(tr("聊天與表單的每次寫入，以及寫入檢查拒絕的操作。只記錄欄位名稱，不記錄內容。", lang))
    outcome = st.selectbox(tr("結果篩選", lang), list(LOG_FILTERS), format_func=lambda key: tr(LOG_FILTERS[key], lang),
                           key="operation_log_outcome")
    try:
        log, _ = call_mcp(settings, "operation_log", {"outcome": None if outcome == "all" else outcome}, host=mcp_host)
    except ModelError as exc:
        st.error(tr_message(str(exc)))
        return
    if not log["records"]:
        st.info(tr("沒有符合的操作紀錄。", lang))
        return
    st.dataframe([{
        tr("時間（UTC）", lang): row["created_at"].replace("T", " ").replace("+00:00", ""),
        tr("來源", lang): tr(LOG_CHANNELS.get(row["channel"], row["channel"]), lang),
        tr("工具", lang): row["tool"],
        tr("對象", lang): tr("、", lang).join(labels.get(key, key) for key in row["targets"]) or "—",
        tr("變更欄位", lang): ", ".join(row["fields"]) or "—",
        tr("決策", lang): tr(LOG_DECISIONS.get(row["decision"], row["decision"]), lang),
        tr("結果", lang): tr(LOG_FILTERS.get(row["outcome"], row["outcome"]), lang),
        tr("錯誤", lang): row["error"] or "—",
    } for row in log["records"]], hide_index=True, width="stretch")


def render_planner(settings, state, *, mcp_host=None):
    lang = current_language()
    reference = datetime.fromisoformat(settings.reference_time)
    labels = task_labels(state["tasks"], lang=lang)
    render_schedule(settings, state, reference, labels, lang, mcp_host)
    st.divider()
    render_workload_analysis(settings, reference, labels, lang, mcp_host)
    st.divider()
    render_tasks(state, reference, labels, lang)
    render_add_task(settings, reference, labels, lang, mcp_host, state)
    if labels:
        render_edit_task(settings, state, reference, labels, lang, mcp_host)
    render_course_import(settings, reference, lang, mcp_host)
    st.divider()
    render_availability(settings, state, reference, lang, mcp_host)
    st.divider()
    render_goals(settings, state, lang, mcp_host)
    st.divider()
    render_learning_profiles(settings, state, lang, mcp_host)
    st.divider()
    render_operation_log(settings, labels, lang, mcp_host)
