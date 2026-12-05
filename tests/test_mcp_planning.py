import asyncio
import json

from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion
from tronclass.mcp_bridge import McpGateway


def test_real_stdio_mcp_discovers_tools_queries_courses_and_builds_the_two_hour_plan(tmp_path):
    settings = Settings()

    async def run():
        async with McpGateway(settings, in_process=False) as gateway:
            assert gateway.protocol_version
            assert {"assignments", "announcements", "personal_tasks", "availability", "task_plan"} <= set(gateway.tools)
            rows = await gateway.call("announcements", {"course_id": "C01"})
            assert "A04" in {row["announcement_id"] for row in rows["records"]}
            result = await gateway.call("task_plan", {"course_id": None, "date": "2026-10-31", "time_budget_minutes": 120})
            assert result["total_minutes"] == 120
            assert [item["task_id"] for item in result["scheduled"]] == ["P01", "P03"]
            assert not any(name in gateway.tools for name in ("run_sql", "shell"))

    asyncio.run(run())


def test_chat_selects_mcp_task_plan_and_returns_data_back_to_the_model():
    calls = []

    class Model:
        def complete(self, messages, *, response_schema=None):
            calls.append(messages)
            if response_schema:
                assert "add_personal_task" not in response_schema["properties"]["calls"]["items"]["properties"]["tool"]["enum"]
                return Completion(json.dumps({"calls": [{"tool": "task_plan", "course_id": None,
                    "date": "2026-10-31", "time_budget_minutes": 120}], "reply": ""}), "fixture", {})
            context = json.loads(messages[0]["content"].split("<course_data>\n")[1].split("\n</course_data>")[0])
            plan = context["tool_results"][0]
            assert plan["total_minutes"] == 120
            return Completion("先整理小組報告資料 45 分鐘，再做資料結構練習 75 分鐘，共兩小時。", "fixture", {})

    settings = Settings()
    result = create_backend(settings, client=Model()).answer(AnswerRequest(
        "我今天只有兩小時，應該先做什麼？", settings.student_id, settings.reference_time))
    assert "45" in result.answer and "75" in result.answer
    assert result.metadata["mcp"]["transport"] == "memory"
    assert "task_plan" in result.metadata["mcp"]["executed_tools"]
    assert result.metadata["model_calls"] == len(calls) == 2


def test_mcp_process_parameters_do_not_receive_model_credentials(monkeypatch):
    from tronclass.mcp_bridge import stdio_parameters
    monkeypatch.setenv("OLLAMA_API_KEY", "fake-parent-model-secret")
    parameters = stdio_parameters(Settings())
    assert "fake-parent-model-secret" not in parameters.model_dump_json()
    assert "OLLAMA_API_KEY" not in parameters.env


def test_compact_catalog_keeps_all_tools_arguments_history_and_query_results():
    from tronclass.assistant import TOOL_DESCRIPTIONS

    class Model:
        def complete(self, messages, *, response_schema=None):
            assert messages[1:] == [*history, {"role": "user", "content": question}]
            if response_schema:
                system = messages[0]["content"]
                assert '"input_schema"' not in system
                assert set(response_schema["properties"]["calls"]["items"]["properties"]) == {
                    "tool", "course_id", "date", "time_budget_minutes"}
                assert set(response_schema["properties"]["calls"]["items"]["properties"]["tool"]["enum"]) == set(TOOL_DESCRIPTIONS)
                for name, description in TOOL_DESCRIPTIONS.items():
                    assert name in system and description in system
                return Completion(json.dumps({"calls": [{"tool": "announcements", "course_id": "C02"}], "reply": ""}), "fixture", {})
            context = json.loads(messages[0]["content"].split("<course_data>\n")[1].split("\n</course_data>")[0])
            assert "A06" in {row["announcement_id"] for row in context["tool_results"][0]["records"]}
            return Completion("依 A06 公告繳交。", "fixture", {})

    history = [{"role": "user", "content": "先前問題"}, {"role": "assistant", "content": "先前回答"}]
    question = "統計作業的更正公告是什麼？"
    settings = Settings()
    result = create_backend(settings, client=Model()).answer(AnswerRequest(question, settings.student_id, settings.reference_time, history))
    assert result.metadata["model_calls"] == 2
