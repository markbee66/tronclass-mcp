import json

import pytest

from tronclass.assistant import parse_plan
from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import CloudflareClaudeClient, ModelError, OllamaClient
from tests.test_llm import model_server


PLAN = {"calls": [{"tool": "announcements", "course_id": "C01"}], "reply": ""}
SCHEMA = {
    "type": "object", "properties": {"reply": {"type": "string"}},
    "required": ["reply"], "additionalProperties": False,
}


@pytest.mark.parametrize("wrapper", ["{}", "我會查詢公告。\n```json\n{}\n```", "查詢計畫如下\n{}\n請依此查詢。"])
def test_parser_accepts_one_complete_plan_with_surrounding_explanation(wrapper):
    text = wrapper.format(json.dumps(PLAN))
    assert parse_plan(text, {"C01"}) == (PLAN["calls"], "")


def test_parser_uses_queries_when_a_plan_also_contains_draft_reply():
    text = json.dumps({**PLAN, "reply": "我會查詢後回答。"})
    assert parse_plan(text, {"C01"}) == (PLAN["calls"], "")


@pytest.mark.parametrize("text", [
    json.dumps(PLAN) + "\n" + json.dumps(PLAN),
    '[{"calls": [], "reply": "回答"}]',
    '{"calls": [], "reply": ""}',
    '{"calls":',
    '我認為作業可以晚交。',
    '{"calls":[{"tool":"run_sql","course_id":"C01"}],"reply":""}',
])
def test_parser_rejects_ambiguous_incomplete_and_unauthorized_plans(text):
    with pytest.raises(ModelError, match="查詢計畫"):
        parse_plan(text, {"C01"})


def test_ollama_planning_sends_schema_but_regular_completion_stays_text(model_server):
    url, state = model_server
    client = OllamaClient(Settings(model="fixture-model", base_url=url), api_key="fake-plan-key")
    client.complete([], response_schema=SCHEMA)
    client.complete([])
    planning, answering = [request[1] for request in state["requests"]]
    assert planning["response_format"] == {
        "type": "json_schema", "json_schema": {"name": "course_query_plan", "strict": True, "schema": SCHEMA},
    }
    assert "response_format" not in answering
    assert all(payload["stream"] is False and "max_tokens" not in payload for payload in (planning, answering))
    assert all(header["Authorization"] == "Bearer fake-plan-key" for header in state["headers"])


def test_cloudflare_planning_uses_messages_json_schema(model_server, monkeypatch):
    url, state = model_server
    monkeypatch.setenv("CLOUDFLARE_API_TOKEN", "fake-cloudflare-plan-key")
    state["body"] = {"content": [{"type": "text", "text": json.dumps(PLAN)}], "stop_reason": "end_turn"}
    client = CloudflareClaudeClient(Settings(provider="cloudflare", base_url=url, model="anthropic/fixture"))
    client.complete([], response_schema=SCHEMA)
    client.complete([])
    planning, answering = [request[1] for request in state["requests"]]
    assert planning["output_config"] == {"format": {"type": "json_schema", "schema": SCHEMA}}
    assert "output_config" not in answering
    assert planning["max_tokens"] == answering["max_tokens"] == 2048
    assert "seed" not in planning and "response_format" not in planning


def test_whole_workflow_sends_allowed_tools_and_courses_in_the_schema(model_server, monkeypatch):
    url, state = model_server
    state["body"]["choices"][0]["message"]["content"] = json.dumps(PLAN)
    client = OllamaClient(Settings(model="fixture-model", base_url=url), api_key="fake-workflow-key")
    original_request = client._request

    def request(path, payload, **kwargs):
        result = original_request(path, payload, **kwargs)
        state["body"]["choices"][0]["message"]["content"] = "依 A04，截止時間為 11/13 中午 12:00。"
        return result

    monkeypatch.setattr(client, "_request", request)
    settings = client.settings
    result = create_backend(settings, client=client).answer(AnswerRequest(
        "資料結構作業三什麼時候截止？", settings.student_id, settings.reference_time))
    planning, answering = [record[1] for record in state["requests"]]
    schema = planning["response_format"]["json_schema"]["schema"]
    call_fields = schema["properties"]["calls"]["items"]["properties"]
    assert {"announcements", "assignments", "materials", "student_grade_items"} <= set(call_fields["tool"]["enum"])
    assert set(call_fields["course_id"]["enum"]) == {None, "C01", "C02", "C03", "C04"}
    assert schema["additionalProperties"] is False
    assert "response_format" not in answering
    assert "A04" in answering["messages"][0]["content"]
    assert result.answer == "依 A04，截止時間為 11/13 中午 12:00。"
    assert result.metadata["model_calls"] == 4  # planner, reviewer, answerer, reviewer


def test_rejected_schema_does_not_trigger_another_model_request(model_server):
    url, state = model_server
    state["status"] = 400
    with pytest.raises(ModelError, match="400.*JSON Schema"):
        OllamaClient(Settings(model="fixture-model", base_url=url)).complete([], response_schema=SCHEMA)
    assert len(state["requests"]) == 1
