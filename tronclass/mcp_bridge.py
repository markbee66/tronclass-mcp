"""MCP host connection and synchronous UI entry point, with no model credentials."""

import asyncio
import json
import sys

from mcp import Client
from mcp.client.stdio import StdioServerParameters

from tronclass.config import ROOT
from tronclass.llm import ModelError
from tronclass.planning import planner_path
from tronclass.mcp_host import McpHost, session_mcp_host


def stdio_parameters(settings):
    return StdioServerParameters(
        command=sys.executable,
        args=["-m", "tronclass.mcp_server", "--db", str(settings.db_path),
              "--student", settings.student_id, "--reference-time", settings.reference_time],
        cwd=str(ROOT),
        env={"TRONCLASS_PLANNER_DB_PATH": str(planner_path()), "PYTHONIOENCODING": "utf-8"},
    )


server_target = stdio_parameters


class McpGateway:
    def __init__(self, settings, *, in_process=None, planner_db_path=None):
        target = stdio_parameters(settings) if in_process is False else server_target(settings)
        if isinstance(target, StdioServerParameters) and planner_db_path is not None:
            target.env = {**(target.env or {}), "TRONCLASS_PLANNER_DB_PATH": str(planner_db_path)}
        self.transport = "stdio" if isinstance(target, StdioServerParameters) else "memory"
        self.client = Client(target, read_timeout_seconds=20)
        self.tools = {}
        self.executed_tools = []
        self.disconnected = False

    async def __aenter__(self):
        try:
            await self.client.__aenter__()
            cursor = None
            while True:
                page = await self.client.list_tools(cursor=cursor)
                self.tools.update({tool.name: tool for tool in page.tools})
                if page.next_cursor is None:
                    break
                cursor = page.next_cursor
        except BaseException as exc:
            try:
                await self.client.__aexit__(*sys.exc_info())
            finally:
                if isinstance(exc, Exception):
                    raise ModelError("無法連線本機 MCP，請確認套件已安裝且資料檔可讀取。") from None
                raise
        return self

    async def __aexit__(self, *args):
        try:
            return await self.client.__aexit__(*args)
        except ExceptionGroup:
            if args[1] is not None:
                raise args[1].with_traceback(args[2]) from None
            raise ModelError("MCP 連線中斷，請重新執行本機工具服務。") from None

    @property
    def protocol_version(self):
        return self.client.protocol_version

    async def call(self, name, arguments):
        if name not in self.tools:
            raise ModelError("MCP 沒有提供此工具。")
        try:
            result = await self.client.call_tool(name, arguments)
        except Exception:
            self.disconnected = True
            raise ModelError("MCP 連線中斷，請重新執行本機工具服務。") from None
        data = result.structured_content
        if data is None and len(result.content) == 1 and result.content[0].type == "text":
            try:
                data = json.loads(result.content[0].text)
            except (ValueError, TypeError):
                pass
        if result.is_error or not isinstance(data, dict):
            raise ModelError(f"MCP 工具 {name} 執行失敗，請檢查輸入與資料。")
        self.executed_tools.append(name)
        return data

    def metadata(self):
        return {"transport": self.transport, "protocol_version": self.protocol_version,
                "server": self.client.server_info.name if self.client.server_info else None,
                "discovered_tools": list(self.tools), "executed_tools": list(self.executed_tools)}


def call_mcp(settings, tool, arguments=None, *, host=None):
    async def run():
        async with (host.gateway(settings) if host is not None else McpGateway(settings)) as gateway:
            result = await gateway.call(tool, arguments or {})
            return result, gateway.metadata()
    try:
        return asyncio.run(run())
    except ModelError:
        raise
    except Exception:
        raise ModelError("本機 MCP 操作失敗，請確認輸入、資料與套件安裝。") from None
