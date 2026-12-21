import pytest
from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass import semantic


class NoGeneration:
    def complete(self, *args, **kwargs):
        raise AssertionError("unexpected generation")


@pytest.mark.parametrize("question,tool", [
    ("今天幫我排讀書計畫", "task_plan"),
    ("我今天有多少可用時間？", "availability"),
    ("這週工作量排得完嗎？", "workload_overview"),
])
def test_local_calculation(question, tool):
    s = Settings(direct_course_queries=True)
    result = create_backend(s, client=NoGeneration()).answer(AnswerRequest(question, s.student_id, s.reference_time))
    assert result.metadata["mcp"]["executed_tools"] == ["courses", tool]
    assert result.metadata["model_calls"] == 0 and result.answer
    if tool == "availability":
        assert "120" in result.answer


@pytest.mark.parametrize("question", [
    "我已經交了哪些作業", "我今天有哪些課", "我還欠哪些統計學作業", "我還欠哪些作業順便刪除待辦",
    "把今天的安排取消", "我昨天還欠哪些作業", "我要看上次的排程", "下一個呢",
    "我今天作業還沒交請標記完成", "這週和下週工作量比較", "我有什麼作業還沒交要怎麼補交",
])
def test_unsafe_or_ambiguous_never_reaches_encoder(question, monkeypatch):
    monkeypatch.setattr(semantic, "scores", lambda text: pytest.fail("unsafe input"))
    assert semantic.classify(question) is None


def test_low_score_tie_and_wrong_intent_fall_back(monkeypatch):
    for values in ({"pending": .5}, {"pending": .92, "courses": .91}, {"courses": .97}):
        monkeypatch.setattr(semantic, "scores", lambda text: values)
        assert semantic.classify("我還欠哪些功課") is None


@pytest.mark.parametrize("question,intent", [
    ("我還欠哪些功課", "pending"), ("有哪些功課我還沒繳", "pending"),
    ("我這學期修了哪幾門課", "courses"), ("今天有什麼要忙的", "plan"),
    ("今天還有多少空檔", "availability"), ("這禮拜的工作量能消化完嗎", "workload"),
])
def test_local_embeddings(question, intent):
    if not semantic.available():
        pytest.skip("optional BGE files not installed")
    assert semantic.classify(question)["intent"] == intent


@pytest.mark.parametrize("question,tool", [
    ("有什麼東西還沒交嗎", "course_work"), ("最近有什麼作業要趕", "course_work"),
    ("今天有什麼要忙的", "task_plan"), ("我這禮拜時間夠不夠用", "workload_overview"),
    ("明天我有幾分鐘可以念書", "availability"), ("我這學期修了幾門課", "courses"), ("課程有哪些？", "courses"),
])
def test_embedding_to_mcp(question, tool):
    if not semantic.available():
        pytest.skip("optional BGE files not installed")
    s = Settings(direct_course_queries=True, auto_thinking=True, thinking_profile="qwen3.8-27b")
    result = create_backend(s, client=NoGeneration()).answer(AnswerRequest(question, s.student_id, s.reference_time))
    meta = result.metadata
    assert meta["mcp"]["executed_tools"][-1] == tool and meta["model_calls"] == 0
    assert meta["local_routing"]["model"] == "bge-small-zh-v1.5"
    assert meta["thinking_advice"]["applied"] is False
    if tool == "courses":
        assert "4 門" in result.answer
    if tool == "availability":
        assert "2026-11-01" in result.answer


def test_missing_model_uses_normal_fallback(monkeypatch, tmp_path):
    monkeypatch.setattr(semantic, "BASE", tmp_path)
    assert semantic.classify("今天有什麼要忙的") is None


@pytest.mark.parametrize("model", ["@cf/qwen/qwen3.8-27b", "@cf/zai-org/glm-4.7-flash"])
def test_both_workers_route_identical_read_requests(model):
    s = Settings(provider="cloudflare_workers", model=model, direct_course_queries=True, auto_thinking=True)
    backend = create_backend(s, client=NoGeneration())
    for question in ("早安我需要完成甚麼", "早安我今天要完成甚麼作業", "我今天要完成的作業", "我還要做什麼"):
        result = backend.answer(AnswerRequest(question, s.student_id, s.reference_time))
        assert result.metadata["mcp"]["executed_tools"] == ["courses", "course_work", "task_plan"]
        assert result.metadata["model_calls"] == 0
        assert "未繳 8" in result.answer and "今日個人安排" in result.answer
        if "今天" not in question:
            assert "未指定日期" in result.answer


@pytest.mark.parametrize("question,tool", [
    ("今天什麼時候有空", "availability"), ("我今天可以讀多久", "availability"),
    ("這星期忙得完嗎", "workload_overview"), ("這週時間夠用嗎", "workload_overview"), ("我這週工作量大嗎", "workload_overview"),
    ("我這學期上了哪些課", "courses"), ("我選了哪些科目", "courses"),
    ("今天要處理哪些事情", "task_plan"), ("我今天有什麼作業到期", "course_work"),
    ("還有哪些功課沒做完", "course_work"),
])
def test_more_spoken_variants(question, tool):
    if not semantic.available():
        pytest.skip("optional BGE files not installed")
    s = Settings(direct_course_queries=True)
    result = create_backend(s, client=NoGeneration()).answer(AnswerRequest(question, s.student_id, s.reference_time))
    assert result.metadata["mcp"]["executed_tools"][-1] == tool


@pytest.mark.parametrize("question", [
    "早安我需要完成甚麼，幫我保存", "我今天有幾堂課", "我今天有什麼", "我有哪些課還沒修", "我今天排了什麼", "哪些課程有作業", "我已經修了哪些課",
    "今天有空做什麼", "明天有哪些作業沒交", "我今天要完成的作業是統計嗎", "我還欠哪些作業和待辦",
    "我這週和下週要交的功課有哪些", "我今天還有幾小時能做統計", "我還有哪些已繳作業", "今天排程有哪些衝突",
])
def test_more_restricted_questions(question):
    import asyncio
    from tronclass.direct_query import direct_course_lookup
    assert asyncio.run(direct_course_lookup(question, [], None, Settings().reference_time)) is None
