"""Personal task and availability forms backed by MCP tools."""

from datetime import datetime, time

import streamlit as st

from tronclass.database import serialize_snapshot
from tronclass.fingerprints import sha256
from tronclass.llm import ModelError
from tronclass.mcp_bridge import call_mcp
from tronclass.planning import IMPORTANCE, STATUSES


def render_plan(plan):
    st.write(f"已安排 {plan['total_minutes']} 分鐘，可用時段共 {plan['available_minutes']} 分鐘。")
    st.caption(plan["scope"])
    for number, task in enumerate(plan["scheduled"], 1):
        st.markdown(f"**{number}. {task['title']} · {task['minutes']} 分鐘**")
        for segment in task["segments"]:
            start = datetime.fromisoformat(segment["start_at"]).strftime("%H:%M")
            finish = datetime.fromisoformat(segment["end_at"]).strftime("%H:%M")
            st.write(f"{start}–{finish}")
        st.write(task["reason"])
        if task["late"]:
            st.warning("此安排預計超過任務截止時間，請確認是否仍能繳交或調整工作。")
    if not plan["scheduled"]:
        st.info("目前沒有可安排的任務，請確認可用時段、預估工時與前置任務。")
    if plan["unscheduled"]:
        with st.expander("本次未安排的任務"):
            st.dataframe([{"任務": item["title"], "原因": item["reason"]} for item in plan["unscheduled"]],
                         hide_index=True, width="stretch")


def render_planner(settings, state, *, mcp_host=None):
    reference = datetime.fromisoformat(settings.reference_time)
    st.subheader("我的待辦與可用時段")
    st.caption("初始資料為模擬情境，新增內容會儲存在本機。規劃使用左側設定的情境時間。")
    labels = {task["task_id"]: task["title"] for task in state["tasks"]}
    st.dataframe([{
        "任務": task["title"], "來源": {"personal": "個人", "group": "小組", "course": "課程"}[task["source"]],
        "預估分鐘": task["estimated_minutes"], "重要性": IMPORTANCE[task["importance"]],
        "截止時間": task["deadline"], "狀態": STATUSES[task["status"]],
        "前置任務": "、".join(labels.get(key, key) for key in task["dependencies"]),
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
