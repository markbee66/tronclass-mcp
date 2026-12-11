"""Room controls for the Streamlit app; the database owns saved history."""
import streamlit as st
from collections import Counter

from tronclass.conversations import ConversationError
from tronclass.dialogue import EMPTY_FOCUS, validate_focus
from tronclass.i18n import current_language, tr, tr_message
from tronclass.task_presentation import task_labels


def render_task_choice(repo, room, tasks, *, disabled=False):
    lang = current_language()
    labels = task_labels(tasks, lang=lang)
    focus = room.get('focus') or EMPTY_FOCUS
    current = next((item['entity_id'] for item in focus['candidates']
                    if focus['confirmed'] and item['type'] == 'task'), None)
    if current in labels:
        st.caption(tr('目前任務：', lang) + labels[current])
    elif current:
        st.caption(tr('目前任務已不在待辦清單中，請重新選擇。'))
    with st.expander(tr('選擇目前任務')):
        st.caption(tr('同名待辦可依剩餘工時與工作說明選擇。選定後可用「這件任務」接續操作。'))
        key = 'chat_task_choice_' + room['id']
        options = [None, *labels]
        if st.session_state.get(key) not in options:
            st.session_state.pop(key, None)
        selected = st.selectbox(tr('目前任務'), options, index=options.index(current) if current in labels else 0,
                                format_func=lambda k: labels.get(k, tr('請選擇待辦')), key=key, disabled=disabled)
        if st.button(tr('選定任務'), key='confirm_chat_task_' + room['id'], disabled=disabled or selected is None):
            catalog = [{'type':'task', 'course_id':item.get('course_id'), 'entity_id':item['task_id']} for item in tasks]
            chosen = next(item for item in catalog if item['entity_id'] == selected)
            repo.set_focus(room['id'], room['revision'], validate_focus({'candidates':[chosen], 'confirmed':True}, catalog))
            st.rerun()
        if current and st.button(tr('取消目前任務'), key='clear_chat_task_' + room['id'], disabled=disabled):
            repo.set_focus(room['id'], room['revision'], EMPTY_FOCUS)
            st.rerun()


def _reload():
    st.session_state.pop("loaded_chat", None)


def _action(repo, action, *args):
    try:
        if action == "create":
            st.session_state.chat_room = repo.create()["id"]
        elif action == "delete":
            repo.delete(*args)
            st.session_state.chat_room = repo.last_room()
        elif action == "rename":
            room_id, name_key, revision = args
            repo.rename(room_id, st.session_state[name_key], revision)
        else:
            getattr(repo, action)(*args)
        if action in {"clear", "delete"}:
            st.session_state.get("pending_chat_turns", {}).pop(args[0], None)
        st.session_state.pop("confirm_chat_delete", None)
        _reload()
    except ConversationError as exc:
        st.session_state.chat_storage_notice = str(exc)


def restore_room(room):
    st.session_state.messages = room["messages"]
    st.session_state.records = room["records"]
    st.session_state.dialogue_focus = room["focus"]
    st.session_state.chat_revision = room["revision"]
    st.session_state.loaded_chat = (room["id"], room["revision"])
    st.session_state.failed_question = None


def restore_committed_turn(room, question, answer, record, focus):
    """The committed transaction is known; do not obscure success with another read."""
    restore_room({**room, "revision": room["revision"] + 1, "focus": focus,
                  "messages": [*room["messages"], {"role": "user", "content": question},
                               {"role": "assistant", "content": answer}],
                  "records": [*room["records"], record]})


def render_rooms(repo):
    scope = repo.scope
    if st.session_state.get("conversation_scope") != scope:
        st.session_state.conversation_scope = scope
        st.session_state.pop("chat_room", None)
        st.session_state.pop("loaded_chat", None)
        st.session_state.pop("pending_chat_turns", None)
    rooms = repo.list_rooms()
    if not rooms:
        rooms = [repo.create()]
    names = {room["id"]: room["name"] for room in rooms}
    counts = Counter(names.values())
    labels = {}
    numbered = Counter()
    for room_id in sorted(names):
        name = names[room_id]
        numbered[name] += 1
        shown = tr(name) if name == "新聊天室" else name
        label = shown if counts[name] == 1 else f"{shown}（{numbered[name]}）"
        while label in labels.values():
            label += " ·"
        labels[room_id] = label
    if st.session_state.get("chat_room") not in names:
        previous = repo.last_room()
        st.session_state.chat_room = previous if previous in names else rooms[0]["id"]
    st.subheader(tr("聊天室"))
    st.button(tr("新增聊天室"), on_click=_action, args=(repo, "create"))
    selected = st.selectbox(tr("選擇聊天室"), list(names), format_func=labels.get, key="chat_room")
    room = repo.load(selected)
    if st.session_state.get("loaded_chat") != (room["id"], room["revision"]):
        restore_room(room)
        repo.select(selected)
    with st.expander(tr("管理聊天室")):
        name_key = "chat_name_" + selected
        st.text_input(tr("聊天室名稱"), value=room["name"], key=name_key, max_chars=120)
        st.button(tr("儲存聊天室名稱"), on_click=_action,
                  args=(repo, "rename", selected, name_key, room["revision"]))
        st.button(tr("清除對話"), on_click=_action, args=(repo, "clear", selected, room["revision"]))
        if st.button(tr("刪除聊天室")):
            st.session_state.confirm_chat_delete = selected
        if st.session_state.get("confirm_chat_delete") == selected:
            st.warning(tr("刪除後將移除此聊天室的所有訊息與記憶。"))
            st.button(tr("確認刪除聊天室"), on_click=_action, args=(repo, "delete", selected, room["revision"]))
            if st.button(tr("取消刪除")):
                st.session_state.pop("confirm_chat_delete", None)
                st.rerun()
    if notice := st.session_state.pop("chat_storage_notice", None):
        st.error(tr_message(notice))
    st.caption(tr("對話會自動保存，直到你手動清除或刪除。"))
    return room
