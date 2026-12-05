"""Session-owned local MCP connection; no model client or credentials live here."""

import asyncio
import atexit
from concurrent.futures import Future
from dataclasses import dataclass
from pathlib import Path
import threading
import weakref

from tronclass.config import Settings
from tronclass.llm import ModelError
from tronclass.planning import planner_path


@dataclass(frozen=True)
class _LocalScope:
    db_path: Path
    student_id: str
    reference_time: str
    planner_db_path: Path

    @classmethod
    def from_settings(cls, settings):
        return cls(Path(settings.db_path).resolve(), settings.student_id,
                   settings.reference_time, planner_path())

    def settings(self):
        # Deliberately do not retain the caller's model URL, options or client.
        return Settings(db_path=self.db_path, student_id=self.student_id,
                        reference_time=self.reference_time)


_workers = weakref.WeakSet()


def close_mcp_hosts():
    """Release live local connections at process exit (also used by tests)."""
    for worker in list(_workers):
        worker.close()


atexit.register(close_mcp_hosts)


class _McpWorker:
    """Enter, use and exit the SDK context in one task on one event loop."""

    def __init__(self, scope):
        self.scope = scope
        self.ready = Future()
        self.closing = threading.Event()
        self.stopped = threading.Event()
        self.loop = self.task = self.queue = None
        self.thread = threading.Thread(target=self._run, name="tronclass-mcp", daemon=True)
        _workers.add(self)
        self.thread.start()

    def _run(self):
        try:
            asyncio.run(self._serve())
        except BaseException:
            # Only sanitized errors cross the local transport boundary.
            pass
        finally:
            self.closing.set()
            if not self.ready.done():
                self.ready.set_exception(ModelError("無法連線本機 MCP，請確認套件已安裝且資料檔可讀取。"))
            self.stopped.set()

    async def _serve(self):
        from tronclass.mcp_bridge import McpGateway

        self.loop = asyncio.get_running_loop()
        self.task = asyncio.current_task()
        self.queue = asyncio.Queue()
        try:
            if self.closing.is_set():
                return
            async with McpGateway(self.scope.settings(), planner_db_path=self.scope.planner_db_path) as gateway:
                self.ready.set_result(True)
                while True:
                    tool, arguments, future = await self.queue.get()
                    try:
                        gateway.executed_tools.clear()
                        result = ((dict(gateway.tools), gateway.metadata()) if tool is None
                                  else await gateway.call(tool, arguments))
                        future.set_result(result)
                    except asyncio.CancelledError:
                        future.set_exception(ModelError("MCP 連線已關閉，本次操作未取得結果。"))
                        raise
                    except Exception as exc:
                        if gateway.disconnected:
                            self.closing.set()
                        future.set_exception(exc if isinstance(exc, ModelError) else
                                             ModelError("本機 MCP 操作失敗，請確認輸入、資料與套件安裝。"))
                    finally:
                        # Never retain the last request/result while the worker is idle.
                        tool = arguments = future = result = None
                    if gateway.disconnected:
                        return
        finally:
            self.closing.set()
            if not self.ready.done():
                self.ready.set_exception(ModelError("無法連線本機 MCP，請確認套件已安裝且資料檔可讀取。"))
            while not self.queue.empty():
                _, _, pending = self.queue.get_nowait()
                pending.set_exception(ModelError("MCP 連線中斷，請重新執行本機工具服務。"))

    def request(self, tool, arguments):
        self.ready.result()
        future = Future()

        def enqueue():
            if self.closing.is_set():
                future.set_exception(ModelError("MCP 連線中斷，請重新執行本機工具服務。"))
            else:
                self.queue.put_nowait((tool, arguments, future))

        try:
            self.loop.call_soon_threadsafe(enqueue)
        except RuntimeError:
            raise ModelError("MCP 連線中斷，請重新執行本機工具服務。") from None
        return future.result()

    def close(self):
        self.closing.set()
        if self.loop is not None and self.task is not None and not self.stopped.is_set():
            try:
                self.loop.call_soon_threadsafe(self.task.cancel)
            except RuntimeError:
                pass
        if threading.current_thread() is not self.thread:
            self.thread.join(timeout=5)


class _BorrowedGateway:
    """Per-operation tool log over the session's actual MCP connection."""

    def __init__(self, host):
        self.host = host
        self.tools = {}
        self.executed_tools = []
        self._metadata = {}

    async def __aenter__(self):
        self.tools, self._metadata = await asyncio.to_thread(self.host._request, None, {})
        return self

    async def __aexit__(self, *args):
        return False

    @property
    def protocol_version(self):
        return self._metadata["protocol_version"]

    async def call(self, name, arguments):
        data = await asyncio.to_thread(self.host._request, name, arguments)
        self.executed_tools.append(name)
        return data

    def metadata(self):
        return {**self._metadata, "executed_tools": list(self.executed_tools)}


class McpHost:
    """Reuse only a student's local transport, never tool results or model clients."""

    def __init__(self, settings):
        self.scope = _LocalScope.from_settings(settings)
        self.closed = False
        self._worker = None
        self._finalizer = None
        self._lock = threading.Lock()

    def matches(self, settings):
        return not self.closed and self.scope == _LocalScope.from_settings(settings)

    def _request(self, tool, arguments):
        with self._lock:
            if self.closed:
                raise ModelError("本機 MCP 連線已關閉。")
            if self._worker is None or self._worker.closing.is_set():
                if self._finalizer is not None:
                    self._finalizer()
                self._worker = _McpWorker(self.scope)
                self._finalizer = weakref.finalize(self, self._worker.close)
            worker = self._worker
        # A failed call is never retried. A later explicit operation may reconnect.
        return worker.request(tool, arguments)

    def gateway(self, settings):
        if self.matches(settings):
            return _BorrowedGateway(self)
        from tronclass.mcp_bridge import McpGateway
        return McpGateway(settings)

    def close(self):
        with self._lock:
            self.closed = True
            if self._finalizer is not None:
                self._finalizer()

    def __enter__(self):
        return self

    def __exit__(self, *args):
        self.close()


def session_mcp_host(state, settings):
    """One owner per web session; local identity/time/path changes release it."""
    host = state.get("_mcp_host")
    if host is None or not host.matches(settings):
        if host is not None:
            host.close()
        host = McpHost(settings)
        state["_mcp_host"] = host
    return host
