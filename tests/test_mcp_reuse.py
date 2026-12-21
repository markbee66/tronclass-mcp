import gc
import threading
import weakref
from dataclasses import replace

import pytest

from tronclass.config import Settings
from tronclass.llm import ModelError
from tronclass import mcp_bridge


def test_host_reuses_real_mcp_across_event_loops_and_reads_fresh_writes(monkeypatch):
    starts = []
    enter = mcp_bridge.McpGateway.__aenter__

    async def observed(gateway):
        starts.append(gateway)
        return await enter(gateway)

    monkeypatch.setattr(mcp_bridge.McpGateway, "__aenter__", observed)
    settings = Settings()
    with mcp_bridge.McpHost(settings) as host:
        _, initial = mcp_bridge.call_mcp(settings, "planning_state", host=host)
        added, write = mcp_bridge.call_mcp(settings, "add_personal_task", {
            "title": "即時讀取的新任務", "estimated_minutes": 30, "importance": 3,
            "deadline": None, "source": "personal", "dependencies": [],
        }, host=host)
        state, read = mcp_bridge.call_mcp(settings, "planning_state", host=host)
        assert added["task_id"] in {task["task_id"] for task in state["tasks"]}
        assert initial["executed_tools"] == read["executed_tools"] == ["planning_state"]
        assert write["executed_tools"] == ["add_personal_task"]
        assert len(starts) == 1
        assert read["protocol_version"] and read["transport"] == "memory"
    assert host.closed


def test_session_host_is_private_and_replaced_only_when_local_scope_changes(monkeypatch, tmp_path):
    settings = Settings(base_url="https://model.example/v1", model="fixture")
    session = {}
    first = mcp_bridge.session_mcp_host(session, settings)
    other_session = {}
    other = mcp_bridge.session_mcp_host(other_session, settings)
    try:
        assert other is not first
        assert mcp_bridge.session_mcp_host(session, replace(settings, model="other", temperature=0.5)) is first
        assert mcp_bridge.session_mcp_host(session, replace(settings, base_url="https://other.example/v1")) is first
        assert "model.example" not in repr(first)
        changed = mcp_bridge.session_mcp_host(session, replace(settings, reference_time="2026-11-01T09:00:00+08:00"))
        assert changed is not first and first.closed
        monkeypatch.setenv("TRONCLASS_PLANNER_DB_PATH", str(tmp_path / "other-planner.db"))
        last = mcp_bridge.session_mcp_host(session, replace(settings, reference_time="2026-11-01T09:00:00+08:00"))
        assert last is not changed and changed.closed
        last.close()
    finally:
        other.close()
        session["_mcp_host"].close()


def test_failed_tool_is_not_retried_and_next_explicit_call_keeps_working(monkeypatch):
    settings = Settings()
    calls = []
    original = mcp_bridge.McpGateway.call

    async def observed(gateway, name, arguments):
        calls.append(name)
        return await original(gateway, name, arguments)

    monkeypatch.setattr(mcp_bridge.McpGateway, "call", observed)
    with mcp_bridge.McpHost(settings) as host:
        with pytest.raises(ModelError):
            mcp_bridge.call_mcp(settings, "set_task_status", {"task_id": "missing", "status": "done"}, host=host)
        state, meta = mcp_bridge.call_mcp(settings, "planning_state", host=host)
        assert state["tasks"] and meta["executed_tools"] == ["planning_state"]
        assert calls == ["set_task_status", "planning_state"]


def test_dropped_session_closes_its_real_mcp_connection(monkeypatch):
    closed = threading.Event()
    original = mcp_bridge.McpGateway.__aexit__

    async def observed(gateway, *args):
        try:
            return await original(gateway, *args)
        finally:
            closed.set()

    monkeypatch.setattr(mcp_bridge.McpGateway, "__aexit__", observed)
    settings = Settings()
    host = mcp_bridge.McpHost(settings)
    mcp_bridge.call_mcp(settings, "planning_state", host=host)
    reference = weakref.ref(host)
    del host
    gc.collect()
    assert reference() is None
    assert closed.wait(5)


def test_reusable_host_still_uses_stdio_not_a_direct_tool_bypass(monkeypatch):
    monkeypatch.setattr(mcp_bridge, "server_target", mcp_bridge.stdio_parameters)
    settings = Settings()
    with mcp_bridge.McpHost(settings) as host:
        first, meta = mcp_bridge.call_mcp(settings, "announcements", {"course_id": "C01"}, host=host)
        second, again = mcp_bridge.call_mcp(settings, "task_plan", {"date": "2026-10-31", "time_budget_minutes": 120}, host=host)
        assert first["records"] and second["total_minutes"] == 120
        assert meta["transport"] == again["transport"] == "stdio"
        assert again["executed_tools"] == ["task_plan"]


def test_model_failure_keeps_mcp_alive_and_does_not_retain_model_clients(monkeypatch):
    import json
    from tronclass.contracts import AnswerRequest
    from tronclass.factory import create_backend
    from tronclass.llm import Completion

    starts = []
    enter = mcp_bridge.McpGateway.__aenter__

    async def observed(gateway):
        starts.append(1)
        return await enter(gateway)

    monkeypatch.setattr(mcp_bridge.McpGateway, "__aenter__", observed)

    class Model:
        def __init__(self, fail=False):
            self.fail = fail

        def complete(self, messages, *, response_schema=None):
            if self.fail:
                raise ModelError("fixture model timeout")
            if response_schema:
                return Completion(json.dumps({"calls": [{"tool": "personal_tasks", "course_id": None}], "reply": ""}), "fixture", {})
            return Completion("任務已讀取。", "fixture", {})

    settings = Settings()
    request = AnswerRequest("我的待辦有哪些？", settings.student_id, settings.reference_time)
    with mcp_bridge.McpHost(settings) as host:
        with pytest.raises(ModelError, match="fixture model timeout"):
            create_backend(settings, client=Model(fail=True), mcp_host=host).answer(request)
        model = Model()
        reference = weakref.ref(model)
        backend = create_backend(settings, client=model, mcp_host=host)
        answer = backend.answer(request)
        assert answer.metadata["mcp"]["executed_tools"] == ["courses", "assignments", "personal_tasks"]
        assert answer.metadata['execution_context']['reused_tools'] == ['personal_tasks']
        assert len(starts) == 1
        del model, backend
        gc.collect()
        assert reference() is None
        assert mcp_bridge.call_mcp(settings, "planning_state", host=host)[0]["tasks"]


def test_disconnected_transport_fails_once_then_reconnects_on_next_operation(monkeypatch):
    settings = Settings()
    starts = []
    enter = mcp_bridge.McpGateway.__aenter__
    call = mcp_bridge.Client.call_tool
    failed = False

    async def observed_enter(gateway):
        starts.append(1)
        return await enter(gateway)

    async def observed_call(client, *args, **kwargs):
        nonlocal failed
        if not failed:
            failed = True
            raise ConnectionError("fixture disconnected")
        return await call(client, *args, **kwargs)

    monkeypatch.setattr(mcp_bridge.McpGateway, "__aenter__", observed_enter)
    monkeypatch.setattr(mcp_bridge.Client, "call_tool", observed_call)
    with mcp_bridge.McpHost(settings) as host:
        with pytest.raises(ModelError, match="連線中斷"):
            mcp_bridge.call_mcp(settings, "planning_state", host=host)
        assert len(starts) == 1
        result, _ = mcp_bridge.call_mcp(settings, "planning_state", host=host)
        assert result["tasks"] and len(starts) == 2


def test_scope_mismatch_never_queries_the_original_student(monkeypatch, tmp_path):
    import shutil
    import sqlite3

    path = tmp_path / "course.db"
    shutil.copy2(Settings().db_path, path)
    with sqlite3.connect(path) as con:
        con.execute("INSERT INTO students VALUES ('OTHER', '其他學生')")
    settings = Settings(db_path=path)
    with mcp_bridge.McpHost(settings) as host:
        assert mcp_bridge.call_mcp(settings, "personal_tasks", host=host)[0]["records"]
        other = replace(settings, student_id="OTHER")
        records, meta = mcp_bridge.call_mcp(other, "personal_tasks", host=host)
        assert records["records"] == []
        assert meta["executed_tools"] == ["personal_tasks"]
        assert mcp_bridge.call_mcp(settings, "personal_tasks", host=host)[0]["records"]


def test_same_backend_reuses_mcp_for_follow_ups_outside_the_website(monkeypatch):
    import json
    from tronclass.contracts import AnswerRequest
    from tronclass.factory import create_backend
    from tronclass.llm import Completion

    starts = []
    enter = mcp_bridge.McpGateway.__aenter__

    async def observed(gateway):
        starts.append(1)
        return await enter(gateway)

    class Model:
        def complete(self, messages, *, response_schema=None):
            if response_schema:
                return Completion(json.dumps({"calls": [{"tool": "announcements", "course_id": "C02"}], "reply": ""}), "fixture", {})
            return Completion("依更正公告回答。", "fixture", {})

    monkeypatch.setattr(mcp_bridge.McpGateway, "__aenter__", observed)
    settings = Settings()
    backend = create_backend(settings, client=Model())
    first = backend.answer(AnswerRequest("統計學作業何時交？", settings.student_id, settings.reference_time))
    second = backend.answer(AnswerRequest("那要怎麼繳？", settings.student_id, settings.reference_time,
        [{"role": "user", "content": "統計學作業何時交？"}, {"role": "assistant", "content": first.answer}]))
    assert len(starts) == 1
    assert first.metadata["mcp"]["executed_tools"] == second.metadata["mcp"]["executed_tools"] == [
        "courses", "assignments", "personal_tasks", "announcements"]


def test_closing_host_unblocks_an_active_operation(monkeypatch):
    import asyncio

    started = threading.Event()
    errors = []
    original = mcp_bridge.McpGateway.call

    async def blocked(gateway, name, arguments):
        if name == "planning_state":
            started.set()
            await asyncio.Event().wait()
        return await original(gateway, name, arguments)

    monkeypatch.setattr(mcp_bridge.McpGateway, "call", blocked)
    settings = Settings()
    host = mcp_bridge.McpHost(settings)

    def query():
        try:
            mcp_bridge.call_mcp(settings, "planning_state", host=host)
        except ModelError as exc:
            errors.append(str(exc))

    thread = threading.Thread(target=query, daemon=True)
    thread.start()
    try:
        assert started.wait(5)
    finally:
        host.close()
    thread.join(timeout=5)
    assert not thread.is_alive()
    assert len(errors) == 1 and "連線已關閉" in errors[0]


def test_cancelled_mcp_startup_releases_the_partially_open_client(monkeypatch):
    import asyncio

    exits = []

    class Client:
        def __init__(self, *args, **kwargs):
            pass

        async def __aenter__(self):
            raise asyncio.CancelledError()

        async def __aexit__(self, *args):
            exits.append(1)

    monkeypatch.setattr(mcp_bridge, "Client", Client)

    async def run():
        async with mcp_bridge.McpGateway(Settings()):
            pytest.fail("Cancelled startup must not serve requests")

    with pytest.raises(asyncio.CancelledError):
        asyncio.run(run())
    assert exits == [1]
