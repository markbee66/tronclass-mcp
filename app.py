"""Streamlit frontend. Model orchestration belongs in the backend, not this file."""

import json
from dataclasses import asdict, replace
from datetime import datetime, timezone
from uuid import uuid4

import streamlit as st

from tronclass import config, connection_store
from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.database import CourseRepository, DataError
from tronclass.factory import create_backend
from tronclass.export_privacy import redact_connection
from tronclass.llm import CloudflareClaudeClient, ModelError, create_model_client, validate_ollama_connection
from tronclass.mcp_bridge import call_mcp, session_mcp_host
from tronclass.planner_ui import render_planner
from tronclass.plan_recall import saved_plans
from tronclass.task_presentation import task_labels
from tronclass.chat_ui import render_rooms, restore_committed_turn, render_task_choice
from tronclass.conversations import ConversationRepository, ConversationError, conversation_path, source_identity
from tronclass.i18n import LANGUAGES, current_language, default_language, duration, save_language, tr, tr_joined, tr_message
from tronclass.waiting_ui import WaitingIndicator
from tronclass.thinking_policy import recommend_thinking, MODELS
from tronclass.workload import workload_summary

PANEL = st.query_params.get("sidepanel") == "1"
st.set_page_config(page_title=tr("TronClass 課業助理", current_language()), page_icon="📚", layout="wide",
                   initial_sidebar_state="collapsed" if PANEL else "auto")

SECTIONS = {
    "課程資訊": "courses",
    "授課教師": "course_instructors",
    "課程大綱": "course_outline",
    "公告": "announcements",
    "作業": "assignments",
    "我的繳交紀錄": "submissions",
    "教材活動": "learning_materials",
    "講義段落": "materials",
    "附件": "attachments",
    "附件文字與位置": "attachment_chunks",
    "線上測驗": "quizzes",
    "我的測驗紀錄": "quiz_attempts",
    "我的點名": "attendance_records",
    "成績配分": "grade_categories",
    "我的成績明細": "student_grade_items",
    "我的總成績": "student_course_grades",
    "討論區（非官方）": "discussions",
    "停課日": "no_class_days",
}
THINKING_LABELS = {
    "default": "模型預設", "off": "關閉（非思考）", "low": "低（low）",
    "medium": "中（medium）", "xhigh": "最高（xhigh）",
}
COLUMN_NAMES = {
    "course_id": "課程編號", "name": "名稱", "title": "標題", "content": "內容",
    "announcement_id": "公告編號", "posted_at": "發布時間", "author": "發布人",
    "assignment_id": "作業編號", "start_at": "開始時間", "due": "系統截止時間",
    "submission": "繳交方式", "assignment_type": "作業類型", "unit_name": "章節",
    "status": "狀態", "score": "已公布分數", "actual_score": "已公布實際得分",
    "score_published": "成績已公布", "score_note": "成績備註", "submitted_at": "繳交時間",
    "student_id": "學號", "checkin_at": "點名時間", "source": "來源",
    "note": "備註", "filename": "檔名", "file_type": "格式", "locator_type": "位置類型",
    "locator": "頁／投影片／段落", "section": "段落標題", "body_text": "教材內容",
    "intro_zh": "課程簡介", "intro_en": "英文簡介", "grading_json": "評分方式",
    "late_policy": "遲交規則", "instructor_name": "教師姓名", "role": "角色",
    "course_code": "課程代碼", "subject_code": "科目代碼", "credits": "學分",
    "weekday": "星期", "time": "上課時間", "room": "教室", "weight_percent": "配分比例",
    "published": "總成績已公布", "final_grade": "已公布總成績", "raw_grade": "已公布原始成績",
    "quiz_id": "測驗編號", "open_at": "開放時間", "close_at": "截止時間",
    "max_score": "滿分", "attempt_no": "作答次數", "submission_method": "交卷方式",
    "date": "日期", "reason": "原因", "end_at": "結束時間", "completion_rule": "完成指標",
}


def render_data(snapshot):
    st.subheader(tr("課程資料"))
    st.caption(tr("資料來自 SQLite。這裡顯示原始紀錄；AI 回答不會改寫資料庫。"))
    columns = st.columns(3)
    for column, title, section in zip(columns, ["課程", "公告", "作業"], ["courses", "announcements", "assignments"]):
        column.metric(tr(title), len(snapshot[section]))
    labels = {c["course_id"]: c["name"] for c in snapshot["courses"]}
    course = st.selectbox(tr("課程篩選"), ["全部課程", *labels], format_func=lambda x: labels.get(x, tr(x)))
    selected = st.selectbox(tr("資料類別"), list(SECTIONS), format_func=tr)
    rows = snapshot[SECTIONS[selected]]
    if course != "全部課程":
        rows = [r for r in rows if r.get("course_id", course) == course]
    if selected == "作業":
        st.info(tr("截止時間是作業欄位的原始值。另請查看同課程的公告，資料中保留了改期情境。"))
    if not rows:
        st.info(tr("此範圍沒有資料。"))
        return
    if selected in {"公告", "講義段落", "附件文字與位置", "教材活動", "討論區（非官方）"}:
        for row in rows:
            title = row.get("title") or row.get("section") or row.get("filename") or tr("討論 {post}", post=row.get('post_id'))
            with st.expander(f"{labels.get(row.get('course_id'), '')} · {title}"):
                location = " · ".join(str(row[k]) for k in (
                    "announcement_id", "source", "posted_at", "author", "locator_type", "locator"
                ) if row.get(k) is not None)
                if location:
                    st.caption(location)
                st.text(row.get("content") or row.get("body_text") or tr("（沒有文字內容）"))
    else:
        display = [{tr(COLUMN_NAMES.get(k, k)): v for k, v in row.items() if k != "local_path"} for row in rows]
        st.dataframe(display, width="stretch", hide_index=True)


def run_summary(result):
    """Show only measured values; fields the service did not report stay unknown."""
    meta = result["metadata"]
    timing = meta.get("timing") or {}
    if meta.get("model_called") is False and meta.get('route') == 'direct_course_lookup':
        if (meta.get('local_routing') or {}).get('model'):
            return tr('本機語意辨識 · MCP 工具 · 免用生成式模型 · 總計 {seconds:.2f} 秒',seconds=result['elapsed_seconds'])
        if meta.get('mcp_called'):
            return tr('程式直接查詢，經 MCP，未呼叫模型 · 總計 {seconds:.2f} 秒',seconds=result['elapsed_seconds'])
        return tr('程式直接查詢，未呼叫模型或 MCP · 總計 {seconds:.2f} 秒',seconds=result['elapsed_seconds'])
    if meta.get("model_called") is False:
        return tr("未呼叫模型 · 寒暄快速回覆，未讀取課程資料 · 總計 {seconds:.2f} 秒", seconds=result['elapsed_seconds'])
    parts = [result["model"], tr("總計 {seconds:.2f} 秒", seconds=result['elapsed_seconds'])]
    if timing.get("model_request_seconds") is not None:
        parts += [tr("資料準備 {seconds:.2f} 秒", seconds=timing['preparation_seconds']),
                  tr("模型往返 {seconds:.2f} 秒", seconds=timing['model_request_seconds'])]
    usage = meta.get("usage")
    if isinstance(usage, dict) and usage.get("prompt_tokens") is not None:
        parts.append(tr("輸入 {prompt} / 輸出 {completion} token", prompt=usage['prompt_tokens'],
                        completion=usage.get('completion_tokens', tr('未知'))))
    elif "usage" in meta:
        parts.append(tr("token 用量未提供"))
    return " · ".join([*parts, tr_joined(result["verification"])])


def render_workload(state, reference_time):
    """Saved remaining work against registered time; risk wording stays a capacity check."""
    lang = current_language()
    try:
        summary = workload_summary(state["tasks"], state["availability"], reference_time)
    except ValueError as exc:
        st.warning(tr_message(str(exc)))
        return
    labels = task_labels(state["tasks"], lang=lang)
    risky = len(summary["overdue"]) + len(summary["at_risk"])
    columns = st.columns(5)
    columns[0].metric(tr("剩餘工時"), duration(summary["remaining_minutes"], lang),
                      help=tr("{count} 項未完成；{unknown} 項缺剩餘工時，未計入。", count=summary["open_tasks"],
                              unknown=summary["unestimated_tasks"]))
    columns[1].metric(tr("未來 {days} 天可用時間", days=summary["horizon_days"]), duration(summary["available_minutes"], lang),
                      help=tr("已登錄的可用時段，重疊時段只計一次。"))
    columns[2].metric(tr("{days} 天內截止的工時", days=summary["horizon_days"]), duration(summary["due_soon_minutes"], lang))
    columns[3].metric(tr("高風險任務"), risky, help=tr("已逾期，或截止前已登錄時段不足以完成截止較早的工作。"))
    columns[4].metric(tr("時間缺口"), duration(summary["gap_minutes"], lang),
                      help=tr("{days} 天內截止（含已逾期）的工作連同前置任務，超過同期已登錄時間的分鐘；缺工時的任務未計入。",
                              days=summary["horizon_days"]))
    if summary["overdue"]:
        st.error(tr("已逾期：{tasks}", tasks=tr("、").join(labels[key] for key in summary["overdue"])))
    if summary["at_risk"]:
        st.warning(tr("截止前時間不足：{tasks}", tasks=tr("、").join(labels[key] for key in summary["at_risk"])))
    st.caption(tr("情境時間 {time}。比較已保存的剩餘工時（含未完成的前置任務）與已登錄的可用時段；這是容量檢查，不是排程。",
                  time=reference_time.replace("T", " ")))


def render_record(result, number):
    """Every answer keeps its own summary and evidence; raw JSON stays available but folded."""
    st.caption(run_summary(result))
    meta = result["metadata"]
    advice = meta.get('thinking_advice')
    if advice and advice.get('supported') and meta.get('model_called') is not False:
        applied = '已自動套用' if advice['applied'] else '保留手動設定'
        if advice['applied'] and advice['recommended']=='low' and any(
                s.get('stage')=='answering' and s.get('thinking')=='off' for s in meta.get('stages',[])):
            applied = '已自動套用，初稿關閉思考，查核維持 low'
        st.caption(tr('思考建議：{level}；{reason}；{applied}',level=advice['recommended'],
                      reason=tr(advice['reason']),applied=tr(applied)))
    if not (result["sources"] or result["tool_calls"] or meta.get("updates") or meta.get("collaboration")):
        return
    with st.expander(tr("來源與工具紀錄（第 {number} 則回答）", number=number)):
        if result["sources"]:
            st.markdown(f"**{tr('資料來源')}**")
            st.dataframe([{tr("工具"): item.get("tool"), tr("課程"): item.get("course_id"), tr("編號"): item.get("id"),
                           tr("標題"): item.get("title") or item.get("section") or item.get("locator")}
                          for item in result["sources"]], hide_index=True, width="stretch")
        if result["tool_calls"]:
            st.markdown(f"**{tr('工具呼叫')}**")
            st.dataframe([{tr("工具"): call.get("tool"),
                           tr("參數"): json.dumps({k: v for k, v in call.items() if k != "tool"}, ensure_ascii=False)}
                          for call in result["tool_calls"]], hide_index=True, width="stretch")
        if meta.get("updates"):
            st.markdown(f"**{tr('本輪保存結果')}**")
            st.json(meta["updates"], expanded=False)
        if meta.get("collaboration"):
            st.markdown(f"**{tr('協作紀錄')}**")
            st.caption(tr("依固定順序執行的角色；planner、answerer 與兩個查核代理（plan_reviewer、answer_reviewer）是模型請求，"
                          "其餘由程式執行。被查核的階段最多交回修正一次。拒絕的呼叫不會送到工具服務。"))
            st.dataframe([{tr("角色"): step["role"], tr("動作"): step["action"], tr("工具"): step["tool"] or "—",
                           tr("決策"): step["decision"], tr("結果"): step["outcome"],
                           tr("耗時（秒）"): step["seconds"],
                           tr("摘要"): json.dumps(step["summary"], ensure_ascii=False)}
                          for step in meta["collaboration"]], hide_index=True, width="stretch")
        if meta.get("handoffs"):
            st.markdown(f"**{tr('查核與修正紀錄')}**")
            st.caption(tr("每個模型階段每次嘗試的輸入雜湊、問題、決定與採用理由；完整輸出在下方完整紀錄。"))
            st.dataframe([{tr("階段"): record["stage"], tr("第幾次"): record["attempt"], tr("角色"): record["role"],
                           tr("決策"): record["decision"], tr("理由"): tr_message(record["reason"]),
                           tr("發現的問題"): "、".join(f"{item['source']}:{item['code']}" for item in record["findings"])
                           or "—",
                           tr("輸入雜湊"): (record["input_sha256"] or "—")[:12]}
                          for record in meta["handoffs"]], hide_index=True, width="stretch")
        st.markdown(f"**{tr('完整紀錄')}**")
        st.json({"sources": result["sources"], "tool_calls": result["tool_calls"], "mcp": meta.get("mcp"),
                 "updates": meta.get("updates", []), "tool_results": meta.get("tool_results", []),
                 "stages": meta.get("stages", []), "collaboration": meta.get("collaboration", []),
                 "handoffs": meta.get("handoffs", [])}, expanded=False)


STAGES = {"context": "讀取課程與待辦資料", "planning": "模型規劃查詢", "saving": "核對並保存修改",
          "tools": "執行查詢工具", "answering": "模型撰寫回答", "reviewing": "查核代理審查",
          "revising": "依查核意見修正"}


class ProgressDisplay:
    """Shows the stage actually running and the time so far; a failure names its stage and reason."""

    def __init__(self, status):
        self.status, self.elapsed, self.failed = status, 0.0, False
        self.waiting = WaitingIndicator(status)

    def __call__(self, event):
        self.waiting.observe(event)
        stage, self.elapsed = tr(STAGES[event["stage"]]), event["elapsed"]
        seconds = f"{event['elapsed']:.1f}"
        if event["state"] == "start":
            detail = tr("、").join(event.get("tools") or event.get("actions") or [])
            self.status.update(label=tr("{stage}…", stage=stage)
                               + (f"：{detail}" if detail else ""))
        elif event["state"] == "done":
            self.status.write(tr("✓ {stage}（累計 {seconds} 秒）", stage=stage, seconds=seconds))
        else:
            self.failed = True
            self.waiting.stop()
            self.status.update(label=tr("{stage}失敗（{seconds} 秒）", stage=stage, seconds=seconds),
                               state="error", expanded=True)

    def finish(self):
        self.waiting.stop()
        self.status.update(label=tr("完成（{seconds} 秒）", seconds=f"{self.elapsed:.1f}"), state="complete",
                           expanded=False)

    def abort(self, error):
        self.waiting.stop()
        if not self.failed:  # failed before any stage started, e.g. while creating the model client
            self.status.update(label=tr("未完成"), state="error", expanded=True)


def scroll_chat_to_bottom(revision, *, waiting=False):
    # Only static code and internal state enter this script, never chat content or credentials.
    st.html("""
        <script data-chat-scroll="__PHASE__-__REVISION__">
        (() => {
            const main = document.querySelector('[data-testid="stMain"]');
            if (!main) return;
            const scroll = () => main.scrollTo({top: main.scrollHeight, behavior: "instant"});
            requestAnimationFrame(() => requestAnimationFrame(scroll));
            if (__WAITING__) {
                // Streamlit displays the spinner after a short delay. Include it in the scroll.
                const observer = new MutationObserver(() => {
                    if (main.querySelector('[data-testid="stSpinner"]')) {
                        observer.disconnect();
                        requestAnimationFrame(scroll);
                    }
                });
                observer.observe(main, {childList: true, subtree: true});
                setTimeout(() => observer.disconnect(), 2000);
            }
        })();
        </script>
    """.replace("__REVISION__", str(revision))
       .replace("__PHASE__", "waiting" if waiting else "answer")
       .replace("__WAITING__", "true" if waiting else "false"), unsafe_allow_javascript=True)


def invalidate_connection():
    """Widget callbacks run before rerendering; no credentials enter a scope hash."""
    st.session_state.ollama_connected = False
    st.session_state.ollama_models = []
    st.session_state.connection_revision = st.session_state.get("connection_revision", 0) + 1
    st.session_state.pop("ollama_model_choice", None)


def remember_remote_connection():
    try:
        connection_store.save_connection(st.session_state.get("base_url_ollama_remote", ""),
                                         st.session_state.get("remote_api_key", ""))
        st.session_state.pop("connection_storage_error", None)
    except connection_store.ConnectionStorageError as exc:
        st.session_state.connection_storage_error = str(exc)


def restore_remote_connection():
    fields = ("base_url_ollama_remote", "remote_api_key")
    has_inputs = any(field in st.session_state for field in fields)
    if st.session_state.get("remote_connection_initialized") and has_inputs:
        return
    st.session_state.remote_connection_initialized = True
    if any(st.session_state.get(field, "") for field in fields):
        # Preserve and remember inputs from a session open before this update.
        remember_remote_connection()
        return
    try:
        saved = connection_store.load_connection()
        if saved is not None:
            for field, value in zip(fields, saved):
                st.session_state[field] = value
    except connection_store.ConnectionStorageError as exc:
        st.session_state.connection_storage_error = str(exc)


def change_remote_connection():
    invalidate_connection()
    remember_remote_connection()


def clear_connection():
    invalidate_connection()
    for key in ("remote_api_key", "base_url_ollama_remote"):
        st.session_state[key] = ""
    try:
        connection_store.forget_connection()
        st.session_state.pop("connection_storage_error", None)
    except connection_store.ConnectionStorageError as exc:
        st.session_state.connection_storage_error = str(exc)


def remember_cloudflare_connection():
    try:
        connection_store.save_cloudflare_connection(st.session_state.get("cloudflare_account_id", ""),
                                                    st.session_state.get("cloudflare_api_token", ""))
        st.session_state.pop("cloudflare_storage_error", None)
    except connection_store.ConnectionStorageError as exc:
        st.session_state.cloudflare_storage_error = str(exc)


def restore_cloudflare_connection():
    fields = ("cloudflare_account_id", "cloudflare_api_token")
    if st.session_state.get("cloudflare_connection_initialized") and all(field in st.session_state for field in fields):
        return
    st.session_state.cloudflare_connection_initialized = True
    if any(st.session_state.get(field, "") for field in fields):
        # Migrate fields from an already-open page without requiring re-entry.
        remember_cloudflare_connection()
        return
    try:
        saved = connection_store.load_cloudflare_connection()
        if saved is not None:
            for field, value in zip(fields, saved):
                st.session_state[field] = value
    except connection_store.ConnectionStorageError as exc:
        st.session_state.cloudflare_storage_error = str(exc)


def change_cloudflare_connection():
    invalidate_connection()
    remember_cloudflare_connection()


def clear_cloudflare_connection():
    invalidate_connection()
    for field in ("cloudflare_account_id", "cloudflare_api_token"):
        st.session_state[field] = ""
    st.session_state.cloudflare_connection_initialized = True
    try:
        connection_store.forget_cloudflare_connection()
        st.session_state.pop("cloudflare_storage_error", None)
    except connection_store.ConnectionStorageError as exc:
        st.session_state.cloudflare_storage_error = str(exc)


def choose_model():
    selected = st.session_state.get("ollama_model_choice")
    if selected and selected != "手動輸入":
        st.session_state.model_name_ollama_local = selected
        invalidate_connection()


def remember_language():
    try:
        save_language(st.session_state.ui_language)
        st.session_state.pop("language_storage_error", None)
    except OSError:
        st.session_state.language_storage_error = True


def main():
    initial_render = not st.session_state.get("page_initialized", False)
    st.session_state.page_initialized = True
    st.session_state.setdefault("ui_language", default_language())
    st.sidebar.selectbox("Language / 語言", list(LANGUAGES), format_func=LANGUAGES.get,
                         key="ui_language", on_change=remember_language)
    if st.session_state.get("language_storage_error"):
        st.sidebar.warning(tr("無法保存語言設定，請確認本機使用者資料夾可寫入；目前選擇仍可使用。"))
    if PANEL:
        # Signal readiness only to the embedding extension. No chat data crosses the frame.
        st.html("""
        <style>
          [data-testid="stMainBlockContainer"] { padding: 3.5rem .85rem 1.2rem; }
          [data-testid="stAppDeployButton"], .stAppDeployButton { display:none; }
          [data-testid="stMainBlockContainer"] [data-testid="stVerticalBlock"] { gap:.65rem; }
          [data-testid="stChatMessage"] { padding: .6rem; gap: .4rem; }
          [data-testid="stChatMessage"] p { overflow-wrap: anywhere; }
          [data-testid="stChatMessageAvatarUser"], [data-testid="stChatMessageAvatarAssistant"] { display:none; }
        </style>
        <script>
          const parentOrigin = window.location.ancestorOrigins?.[0];
          if (parentOrigin?.startsWith("chrome-extension://"))
              window.parent.postMessage("tronclass-panel-ready-v1", parentOrigin);
        </script>
        """, unsafe_allow_javascript=True)
    else:
        st.title(tr("📚 TronClass 課業助理"))
    room_controls = st.sidebar.container()
    with st.sidebar:
        st.header(tr("模型設定"))
        providers = {"ollama": "Ollama", "cloudflare_workers": tr("Cloudflare Workers AI（免費額度）"),
                     "cloudflare": "Cloudflare → Claude"}
        # Opening the panel must not probe the remote Ollama service.
        provider = st.selectbox(tr("模型服務"), list(providers), index=1 if PANEL else 0,
                                format_func=providers.get, key="model_provider", on_change=invalidate_connection)
        try:
            defaults = Settings.from_env(provider=provider)
        except (ValueError, OSError) as exc:
            st.error(tr("設定有誤：{error}", error=tr_message(str(exc))))
            st.stop()
        api_key = ""  # UI never falls back to a process-wide Ollama credential.
        cloudflare_account_id = defaults.cloudflare_account_id
        remote = False
        if provider == "ollama":
            mode = st.selectbox(tr("Ollama 連線方式"), ["本機 Ollama", "遠端 Ollama API"], index=1, format_func=tr,
                                key="ollama_mode", on_change=invalidate_connection)
            remote = mode == "遠端 Ollama API"
            mode_key = "remote" if remote else "local"
            if remote:
                restore_remote_connection()
            st.button(tr("清除連線／金鑰"), on_click=clear_connection)
            base_url = st.text_input("API base URL", value="" if remote else defaults.base_url,
                                    key=f"base_url_ollama_{mode_key}",
                                    on_change=change_remote_connection if remote else invalidate_connection,
                                    placeholder=tr("https://<目前入口>/v1"), help=tr("需包含 /v1；金鑰不可放在網址中。") +
                                    (tr("先連線 ZeroTier，再填入 {url}；此固定 VPN 位址可用 HTTP。", url=config.ZEROTIER_GATEWAY_URL) if remote else ""))
            if remote:
                api_key = st.text_input("API key", type="password", key="remote_api_key",
                                        on_change=change_remote_connection,
                                        help=tr("使用目前 Windows 帳戶加密保存，下次開啟自動帶入。遠端請使用 HTTPS，指定 ZeroTier 閘道可在 VPN 內使用 HTTP。"))
                st.caption(tr("網址與金鑰會自動記住；清除連線可刪除保存設定。"))
                model = config.REMOTE_OLLAMA_MODEL
                st.markdown(tr("模型名稱：`{model}`", model=model))
                if st.session_state.get("remote_model_setting") != model:
                    invalidate_connection()
                    st.session_state.remote_model_setting = model
            else:
                model = st.text_input(tr("模型名稱"), value=defaults.model,
                                      key="model_name_ollama_local", on_change=invalidate_connection,
                                      placeholder=tr("填入 ollama list 的完整模型名稱與 tag"))
            if not remote and st.session_state.get("ollama_models"):
                st.selectbox(tr("從模型清單選擇"), ["手動輸入", *st.session_state.ollama_models], format_func=tr,
                             key="ollama_model_choice", on_change=choose_model)
            check_connection = st.button(tr("檢查連線"))
            # Check restored credentials once when a page session opens, never on ordinary reruns.
            if initial_render and remote and base_url.strip() and api_key.strip():
                check_connection = True
            if st.session_state.get("connection_storage_error"):
                st.warning(tr_message(st.session_state.connection_storage_error))
            if st.session_state.get("ollama_connected") and not check_connection:
                st.success(tr("模型服務已連線"))
                if not st.session_state.ollama_models:
                    st.warning(tr("服務尚未提供模型，請聯絡負責人。"))
                elif model and model not in st.session_state.ollama_models:
                    st.warning(tr("清單中沒有此模型名稱，請確認名稱與 tag。"))
        else:
            restore_cloudflare_connection()
            st.button(tr("清除 Cloudflare 帳戶／Token"), on_click=clear_cloudflare_connection)
            cloudflare_account_id = st.text_input("Cloudflare Account ID",
                                                  value=defaults.cloudflare_account_id if "cloudflare_account_id" not in st.session_state else None,
                                                  key="cloudflare_account_id",
                                                  on_change=change_cloudflare_connection,
                                                  help=tr("在 Cloudflare 後台複製 32 位 Account ID；程式會自動產生服務網址。")).strip()
            suffix = "/v1" if provider == "cloudflare" else ""
            base_url = (f"https://api.cloudflare.com/client/v4/accounts/{cloudflare_account_id}/ai{suffix}"
                        if cloudflare_account_id else "")
            api_key = st.text_input("Cloudflare API Token", type="password", key="cloudflare_api_token",
                                    on_change=change_cloudflare_connection,
                                    help=tr("使用目前 Windows 帳戶加密保存，下次開啟自動帶入。留空時使用本機設定或環境變數。"))
            st.caption(tr("Cloudflare 帳戶 ID 與 Token 會自動記住；清除按鈕可刪除已保存的設定。"))
            if st.session_state.get("cloudflare_storage_error"):
                st.warning(tr_message(st.session_state.cloudflare_storage_error))
            api_key = api_key.strip() or config.cloudflare_token()
            if provider == "cloudflare_workers":
                model = st.selectbox(tr("模型名稱"), config.WORKERS_FREE_MODELS,
                                     index=config.WORKERS_FREE_MODELS.index(defaults.model),
                                     key="model_name_cloudflare_workers")
            else:
                model = st.text_input(tr("模型名稱"), value=defaults.model, key="model_name_cloudflare",
                                      placeholder="anthropic/claude-…")
            check_connection = st.button(tr("檢查憑證"))
        temperature = st.number_input("Temperature", min_value=0.0, max_value=1.0 if provider == "cloudflare" else 2.0,
                                      value=defaults.temperature, step=0.1, key=f"temperature_{provider}")
        if provider == "cloudflare":
            st.caption(tr("可直接填入 Cloudflare API Token。問答會使用 Cloudflare 帳戶額度；Claude 模式不使用 seed。"))
        elif provider == "cloudflare_workers":
            st.caption(tr("Workers Free 每日 10,000 Neurons，用完會停止；Workers Paid 超額可能計費。此模式直接使用 Workers AI，不使用 Claude。"))
        max_tokens = defaults.max_tokens
        if provider in {"ollama", "cloudflare_workers"}:
            limit_output = st.checkbox(tr("自訂輸出長度上限"), value=defaults.max_tokens is not None,
                                       key=f"limit_output_{provider}")
            max_tokens = int(st.number_input(tr("最大輸出 token"), min_value=1,
                value=defaults.max_tokens or 8192, step=1024, key=f"max_tokens_{provider}")) if limit_output else None
            st.caption(tr("未勾選時由模型決定輸出長度；仍受模型上下文及連線服務限制。"))
        manual_thinking_override = (st.checkbox(tr('手動覆寫思考程度'),value=False,
                                                key='manual_thinking_override')
                                    if provider in {'ollama','cloudflare_workers'} else False)
        thinking = "default"
        timeout_seconds = defaults.timeout_seconds
        if provider == "cloudflare_workers":
            timeout_seconds = st.number_input(tr("單次請求等待上限（秒）"), min_value=1.0,
                                               value=float(defaults.timeout_seconds), step=30.0,
                                               key="timeout_cloudflare_workers",
                                               help=tr("只調整本機等待時間，不會加速模型；Cloudflare 自己的逾時限制仍可能先觸發。"))
            if model == config.DEFAULT_WORKERS_MODEL:
                thinking = st.selectbox(tr("思考模式"), config.WORKERS_REASONING_LEVELS,
                                       index=(config.WORKERS_REASONING_LEVELS.index(defaults.thinking)
                                              if defaults.thinking in config.WORKERS_REASONING_LEVELS else 0),
                                       format_func=lambda k: tr(THINKING_LABELS[k]), key="thinking_cloudflare_workers", disabled=not manual_thinking_override)
                st.caption(tr("Qwen 模型預設為 xhigh；降低努力值可能影響回答品質，也不保證整題更快。"))
            else:
                glm_modes = {"default": tr("模型預設"), "on": tr("開啟思考"), "off": tr("關閉（非思考）")}
                thinking = st.selectbox(tr("思考模式"), list(glm_modes), format_func=glm_modes.get,
                                       index=list(glm_modes).index(defaults.thinking) if defaults.thinking in glm_modes else 0,
                                       key="thinking_cloudflare_workers_glm", disabled=not manual_thinking_override)
                st.caption(tr("GLM 提供思考開／關，沒有 low／medium／xhigh 努力值；關閉思考可能影響複雜問題的回答品質。"))
        if provider == "ollama":
            default_thinking = "medium" if defaults.thinking == "on" else defaults.thinking
            if st.session_state.get("thinking_ollama") == "on":
                # An already open page may still carry the old three-option value.
                del st.session_state["thinking_ollama"]
                default_thinking = "medium"
            thinking = st.selectbox(tr("思考模式"), list(THINKING_LABELS), format_func=lambda k: tr(THINKING_LABELS[k]),
                                    index=list(THINKING_LABELS).index(default_thinking), key="thinking_ollama", disabled=not manual_thinking_override,
                                    help=tr("模型預設沿用伺服器設定；關閉、低、中與最高需模型服務支援。"))
            st.caption(tr("Qwen3.8 的模型預設為 xhigh；降低思考強度不保證整體回答更快。"))
        thinking_profile = ''
        if provider == 'ollama' and remote:
            thinking_profile = config.REMOTE_OLLAMA_THINKING_PROFILE
        elif provider == 'ollama' and model not in MODELS:
            profiles = {'':'未指定模型種類','qwen3.8-27b':'Qwen3.8 27B','glm-4.7-flash':'GLM4.7 Flash'}
            thinking_profile = st.selectbox(tr('思考能力對應的模型種類'),list(profiles),
                format_func=lambda key: tr(profiles[key]),key='thinking_model_profile')
            st.caption(tr('自訂模型名稱無法辨識底層種類，請依實際安裝的模型指定；這不會切換遠端模型。'))
        supported_thinking = provider != 'cloudflare' and (model in MODELS or bool(thinking_profile))
        auto_thinking = bool(supported_thinking and not manual_thinking_override)
        direct_course_queries = True
        st.caption(tr('預設依問題自動選擇思考程度；簡單課程資訊會自動直接查詢，不需要勾選。'))
        if not supported_thinking and provider != 'cloudflare':
            st.caption(tr('尚未確認底層模型種類，暫時沿用原思考設定；請在連線資料確認一次模型種類。'))
        reference_time = st.text_input(tr("固定情境時間"), value=defaults.reference_time, key="reference_time")
        st.caption(tr("這是模擬資料的參考時間，非電腦目前時間。比較測試時請維持相同設定。"))

    connection_error = ""
    if provider == "ollama":
        if not base_url.strip():
            connection_error = tr("請填入 API base URL，需包含 /v1。")
        elif remote and not api_key.strip():
            connection_error = tr("請填入遠端 API key。")
        else:
            try:
                validate_ollama_connection(base_url.strip(), api_key.strip())
            except ModelError as exc:
                connection_error = str(exc)
    if connection_error and check_connection:
        st.sidebar.error(tr_message(connection_error))

    try:
        # Keep data browsing available while rejecting unsafe connection input.
        settings_url = base_url.strip().rstrip("/")
        if connection_error:
            settings_url = "http://localhost:11434/v1"
        settings = replace(defaults, base_url=settings_url, model=model.strip(),
                           cloudflare_account_id=cloudflare_account_id,
                           temperature=temperature, max_tokens=max_tokens, thinking=thinking,
                           auto_thinking=auto_thinking,thinking_profile=thinking_profile,direct_course_queries=direct_course_queries,
                           timeout_seconds=timeout_seconds, reference_time=reference_time.strip())
        snapshot = CourseRepository(settings.db_path).snapshot(settings.student_id)
        mcp_host = session_mcp_host(st.session_state, settings)
        planner_state, mcp_metadata = call_mcp(settings, "planning_state", host=mcp_host)
    except (DataError, ModelError, ValueError, OSError) as exc:
        st.error(tr_message(str(exc)))
        st.stop()

    try:
        conversations = ConversationRepository(conversation_path(), source_identity(settings.db_path), settings.student_id)
    except ConversationError as exc:
        st.error(tr_message(str(exc)))
        st.stop()

    with st.sidebar:
        if check_connection and not connection_error:
            try:
                client = create_model_client(settings, api_key=api_key)
                if isinstance(client, CloudflareClaudeClient):
                    client.check_credentials()
                    st.success(tr("Cloudflare token 有效"))
                    st.caption(tr("此檢查只確認憑證有效；模型權限與額度需透過實際問答確認。"))
                else:
                    models = client.list_models()
                    if remote and model not in models:
                        raise ModelError(tr("遠端服務缺少指定模型 {model}，請聯絡負責人安裝或確認入口；不會改用其他模型。", model=model))
                    st.session_state.ollama_connected = True
                    st.session_state.ollama_models = models
                    st.rerun()
            except ModelError as exc:
                st.session_state.ollama_connected = False
                st.session_state.ollama_models = []
                st.error(tr_message(str(exc)))
        st.divider()
        st.success(tr("SQLite 已連線"))
        st.caption(tr("本機 MCP 已連線 · {version}", version=mcp_metadata['protocol_version']))
        st.write(snapshot["student"]["name"])
        st.caption(tr("{student} · 所有資料皆為虛構", student=settings.student_id))
        try:
            with room_controls:
                room = render_rooms(conversations)
                st.divider()
        except ConversationError as exc:
            st.error(tr_message(str(exc)))
            st.stop()

    if PANEL:
        with st.expander(tr("工作量摘要")):
            render_workload(planner_state, settings.reference_time)
    else:
        render_workload(planner_state, settings.reference_time)

    chat_tab, data_tab, planner_tab = st.tabs([tr("課業問答"), tr("資料查詢"), tr("待辦與時段")])
    with planner_tab:
        render_planner(settings, planner_state, mcp_host=mcp_host)
    with data_tab:
        render_data(snapshot)
    with chat_tab:
        if PANEL and not connection_error and (not settings.model or not settings.base_url):
            st.caption(tr("可直接查詢模擬課程。需要模型時，請從左上角開啟設定。"))
        elif connection_error or not settings.model or not settings.base_url:
            st.warning(tr_message(connection_error) or tr("請完成模型設定；Cloudflare 需設定帳戶 ID，Ollama 需指定已安裝模型。資料查詢可直接使用。"))
        records = st.session_state.records
        replies = sum(item["role"] == "assistant" for item in st.session_state.messages)
        # Each saved turn adds one assistant reply and one record; older rooms may not line up.
        paired = len(records) == replies
        reply_number = 0
        for message in st.session_state.messages:
            with st.chat_message(message["role"]):
                st.markdown(message["content"])
                if message["role"] == "assistant":
                    reply_number += 1
                    if paired:
                        render_record(records[reply_number - 1]["result"], reply_number)
        if records:
            latest = records[-1]["result"]
            if not paired:
                render_record(latest, len(records))
            meta = latest["metadata"]
            if meta.get("thinking") == "off" and meta.get("reasoning_characters"):
                st.warning(tr("已要求關閉思考，但服務仍回傳思考內容；目前 Ollama 版本或模型可能不支援此設定。"))
            if latest["metadata"].get("finish_reason") == "length":
                st.warning(tr("模型回報回答未完成（length）。請取消或提高自訂輸出上限，並檢查剩餘上下文；調整後重新提問。此狀況已記錄於匯出結果。"))
            (st.sidebar if PANEL else st).download_button(
                tr("下載對話與執行紀錄（JSON）"),
                json.dumps(st.session_state.records, ensure_ascii=False, indent=2),
                file_name="tronclass_conversation.json", mime="application/json",
            )
        if room.get('failures'):
            with st.expander(tr("近期失敗診斷")):
                st.json(room['failures'], expanded=False)
                st.download_button(tr("下載失敗診斷"), json.dumps(room['failures'], ensure_ascii=False, indent=2),
                                   file_name='failure_diagnostics.json', mime='application/json')
        if remote and not connection_error and not st.session_state.get("ollama_connected"):
            st.info(tr("請先按「檢查連線」，確認遠端服務提供指定模型。"))
        model_ready = not connection_error and bool(settings.model and settings.base_url) and (
            not remote or st.session_state.get("ollama_connected", False))
        can_chat = model_ready or settings.direct_course_queries
        pending_turns = st.session_state.setdefault("pending_chat_turns", {})
        try:
            room_ids = {item["id"] for item in conversations.list_rooms()}
        except ConversationError as exc:
            st.error(tr_message(str(exc)))
            st.stop()
        for pending_id, orphan in list(pending_turns.items()):
            if pending_id in room_ids:
                continue
            st.warning(tr("有一份尚未保存的回答所屬聊天室已刪除。你仍可下載這份回答，原聊天室不會恢復。"))
            st.markdown(orphan["answer"])
            st.download_button(tr("下載已刪聊天室的未儲存回答"), json.dumps(orphan, ensure_ascii=False, indent=2),
                               file_name="unsaved_answer.json", mime="application/json", key="orphan_download_" + pending_id)
            if st.button(tr("放棄這份回答"), key="orphan_discard_" + pending_id):
                del pending_turns[pending_id]
                st.rerun()
        pending = pending_turns.get(room["id"])
        if pending:
            st.warning(tr("這份回答尚未保存。請先重試保存或下載留存；未保存前關閉網頁會遺失這份回答。"))
            st.error(tr_message(pending["error"]))
            st.markdown(pending["answer"])
            st.download_button(tr("下載尚未儲存的回答"), json.dumps(pending, ensure_ascii=False, indent=2),
                               file_name="unsaved_answer.json", mime="application/json")
            if st.button(tr("重試保存回答")):
                try:
                    conversations.append(room["id"], pending["revision"], pending["question"], pending["answer"],
                                         pending["record"], pending["focus"])
                except ConversationError as exc:
                    st.error(tr_message(str(exc)))
                else:
                    del pending_turns[room["id"]]
                    restore_committed_turn(room, pending["question"], pending["answer"], pending["record"], pending["focus"])
                    st.rerun()
            if st.button(tr("放棄未儲存的回答")):
                del pending_turns[room["id"]]
                st.rerun()
        try:
            render_task_choice(conversations, room, planner_state['tasks'], disabled=bool(pending))
        except ConversationError as exc:
            st.error(tr_message(str(exc)))
        # The course data is in Chinese: only questions in Chinese can be answered without a model.
        example = tr("例如：資料結構作業三什麼時候截止？") if model_ready else tr(
            "不接模型也能問，例如：{question}", question="資料結構作業三什麼時候截止？")
        question = st.chat_input(example, disabled=not can_chat or bool(pending))
        if st.session_state.failed_question and st.button(tr("重新送出上一題"), disabled=not model_ready):
            question = st.session_state.failed_question
        if can_chat and not pending and question and question.strip():
            try:
                latest_room = conversations.load(room["id"])
            except ConversationError as exc:
                st.error(tr_message(str(exc)))
                st.stop()
            if latest_room["revision"] != room["revision"]:
                st.error(tr("此聊天室已在另一個分頁更新，請重新載入並確認最新對話後再送出。"))
                st.stop()
            operations = st.session_state.setdefault('_learning_operations', {})
            operation_key = (question, latest_room['revision'])
            if operations.get(room['id'], {}).get('key') != operation_key:
                operations[room['id']] = {'key': operation_key, 'id': uuid4().hex}
            request = AnswerRequest(question, settings.student_id, settings.reference_time,
                                    history=latest_room["messages"], focus=latest_room["focus"], operation_id=operations[room["id"]]["id"],
                                    saved_plans=saved_plans(latest_room["records"]))
            with st.chat_message("user"):
                st.markdown(question)
            from tronclass.assistant import CourseAssistant, ModelRequired
            status_message = (tr("正在等待 Workers AI 回應…單次請求逾時設定 {seconds:g} 秒。", seconds=settings.timeout_seconds)
                              if provider == "cloudflare_workers" else tr("處理中…"))
            status = st.status(status_message, expanded=True)
            report = ProgressDisplay(status)
            try:
                with status:
                    st.session_state.chat_scroll_revision = st.session_state.get("chat_scroll_revision", 0) + 1
                    scroll_chat_to_bottom(st.session_state.chat_scroll_revision, waiting=True)
                    advice = recommend_thinking(settings,request.question,request.history)
                    if advice['supported']:
                        st.caption(tr('思考建議：{level}；{reason}；{applied}',level=advice['recommended'],
                            reason=tr(advice['reason']),applied=tr('自動模式（需要模型時套用）' if settings.auto_thinking else '保留手動設定')))
                    client = create_model_client(settings, api_key=api_key)
                    backend = (create_backend(settings, client=client, mcp_host=mcp_host) if model_ready else
                               CourseAssistant(settings, client=client, mcp_host=mcp_host, direct_only=True))
                    result = backend.answer(request, progress=report)
                    if 'thinking_advice' not in result.metadata and advice['supported']:
                        result = replace(result,metadata={**result.metadata,'thinking_advice':advice})
                report.finish()
            except ModelRequired as exc:
                report.abort(str(exc))
                st.warning(tr(str(exc)))
                st.stop()
            except (ModelError, DataError, ValueError, OSError) as exc:
                report.abort(str(exc))
                st.session_state.failed_question = question
                st.error(tr_message(str(exc)))
                if getattr(exc, 'diagnostics', None):
                    diagnostics = redact_connection(exc.diagnostics, settings.base_url, api_key)
                    try:
                        conversations.save_failure(room['id'], latest_room['revision'], diagnostics)
                    except ConversationError as storage_error:
                        st.warning(tr_message(str(storage_error)))
                    with st.expander(tr("本輪失敗診斷")):
                        st.json(diagnostics)
            else:
                # The plans themselves stay in their own answers' records; keep only the references here.
                stored_request = {**asdict(request), "saved_plans": [
                    {"ref": saved["ref"], "answer_number": saved["answer_number"]} for saved in request.saved_plans]}
                record = redact_connection({
                    "timestamp": datetime.now(timezone.utc).isoformat(),
                    "request": stored_request, "result": asdict(result),
                }, settings.base_url, api_key)
                safe_question, safe_answer, safe_focus = redact_connection(
                    [question, result.answer, result.focus], settings.base_url, api_key)
                try:
                    conversations.append(room["id"], latest_room["revision"], safe_question, safe_answer, record, safe_focus)
                except ConversationError as exc:
                    pending_turns[room["id"]] = {"revision": latest_room["revision"], "question": safe_question, "error": str(exc),
                        "answer": safe_answer, "record": record, "focus": safe_focus}
                    st.error(tr_message(str(exc)))
                    st.rerun()
                restore_committed_turn(latest_room, safe_question, safe_answer, record, safe_focus)
                st.session_state.failed_question = None
                st.session_state.get('_learning_operations', {}).pop(room['id'], None)
                st.session_state.chat_scroll_revision = st.session_state.get("chat_scroll_revision", 0) + 1
                st.session_state.pending_answer_scroll = st.session_state.chat_scroll_revision
                st.rerun()
        scroll_revision = st.session_state.pop("pending_answer_scroll", None)
        if scroll_revision is not None and st.session_state.messages:
            scroll_chat_to_bottom(scroll_revision)


if __name__ == "__main__":
    main()
