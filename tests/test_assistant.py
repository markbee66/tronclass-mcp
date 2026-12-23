import json

import pytest
from streamlit.testing.v1 import AppTest

from tronclass.config import ROOT, Settings
from tronclass.contracts import AnswerRequest
from tronclass.factory import create_backend
from tronclass.llm import Completion, ModelError


FIRST = "資料結構作業三什麼時候截止？"
NEEDS_MODEL = "資料結構作業三現在還可以交嗎？"
FOLLOW_UP = "那可以晚交嗎？"
DEADLINE = "依 A04，截止時間為 2026 年 11 月 13 日中午 12:00。"
LATE = "依 A04，逾時系統會自動關閉，無法透過系統晚交。"


class FixtureModel:
    def __init__(self, *texts):
        self.texts = iter(texts)
        self.requests = []
        self.schemas = []

    def complete(self, messages, *, response_schema=None):
        self.requests.append(messages)
        self.schemas.append(response_schema)
        return Completion(next(self.texts), "fixture", {})


def plan(*tools, course="C01"):
    return json.dumps({"calls": [{"tool": tool, "course_id": course} for tool in tools], "reply": ""})


def test_default_chat_understands_follow_up_and_has_no_workflow_selector(monkeypatch):
    import tronclass.llm

    client = FixtureModel(plan("assignments", "announcements"), DEADLINE, plan("announcements"), LATE)
    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    monkeypatch.setattr(tronclass.llm, "create_model_client", lambda *args, **kwargs: client)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    assert not any(widget.key == "assistant_backend" for widget in app.selectbox)
    app.chat_input[0].set_value(NEEDS_MODEL).run()
    app.chat_input[0].set_value(FOLLOW_UP).run()

    assert not app.exception
    assert list(app.session_state["messages"])[-1]["content"] == LATE
    records = app.session_state["records"]
    assert records[0]["result"]["answer"] == DEADLINE
    assert [call["tool"] for call in records[0]["result"]["tool_calls"]] == ["assignments", "announcements"]
    assert [call["tool"] for call in records[1]["result"]["tool_calls"]] == ["announcements"]
    first_plan, first_answer, next_plan, next_answer = client.requests
    assert [schema is not None for schema in client.schemas] == [True, False, True, False]
    assert "C01" in first_plan[0]["content"] and "A04" not in first_plan[0]["content"]
    assert "C01-HW3" in first_answer[0]["content"] and "A04" in first_answer[0]["content"]
    assert "C02-HW3" not in first_answer[0]["content"]
    assert next_plan[1:] == [
        {"role": "user", "content": NEEDS_MODEL}, {"role": "assistant", "content": DEADLINE},
        {"role": "user", "content": FOLLOW_UP},
    ]
    assert "逾時系統將自動關閉" in next_answer[0]["content"]
    assert "C01-HW3" not in next_answer[0]["content"]
    assert "A04" in {source["id"] for source in records[1]["result"]["sources"]}


def test_a_follow_up_to_a_deadline_answered_by_code_reaches_the_model_with_that_answer(monkeypatch):
    import tronclass.llm

    client = FixtureModel(plan("announcements"), LATE)
    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    monkeypatch.setattr(tronclass.llm, "create_model_client", lambda *args, **kwargs: client)
    app = AppTest.from_file(str(ROOT / "app.py"), default_timeout=15).run()
    app.selectbox(key="ollama_mode").select("本機 Ollama").run()
    app.chat_input[0].set_value(FIRST).run()
    assert not app.exception and client.requests == []
    by_code = app.session_state["messages"][-1]["content"]
    assert "2026-11-13（五）12:00" in by_code
    app.chat_input[0].set_value(FOLLOW_UP).run()
    assert not app.exception and app.session_state["messages"][-1]["content"] == LATE
    assert client.requests[0][1:] == [{"role": "user", "content": FIRST}, {"role": "assistant", "content": by_code},
                                      {"role": "user", "content": FOLLOW_UP}]


@pytest.mark.parametrize("invalid_plan", [plan("announcements", course="C99"), plan("sql"), "{}"])
def test_default_backend_rejects_invalid_plans(invalid_plan):
    settings = Settings()
    client = FixtureModel(invalid_plan)
    backend = create_backend(settings, client=client)
    with pytest.raises(ModelError, match="查詢計畫"):
        backend.answer(AnswerRequest(FIRST, settings.student_id, settings.reference_time))
    assert len(client.requests) == 1


def test_default_backend_accepts_a_clarification_without_querying_records():
    settings = Settings()
    reply = "你想查哪一門課的作業？"
    client = FixtureModel(json.dumps({"calls": [], "reply": reply}))
    backend = create_backend(settings, client=client)
    result = backend.answer(AnswerRequest("作業何時截止？", settings.student_id, settings.reference_time))
    assert result.answer == reply
    assert not result.tool_calls and not result.sources
    assert len(client.requests) == 1


@pytest.mark.parametrize("sections,question,course", [
    (("student_grade_items", "grade_categories", "student_course_grades"), "各科目前成績是多少？", None),
    (("materials", "attachment_chunks"), "用資料結構講義解釋 AVL 旋轉", "C01"),
    (("attendance_records",), "我統計學有缺席嗎？", "C02"),
    (("assignments", "submissions"), "我還有哪些作業沒交？", None),
    (("quizzes", "quiz_attempts"), "我考過哪些小考？", None),
    (("courses", "course_instructors", "course_outline", "semester", "no_class_days"), "下週上課時間和停課日？", None),
    (("learning_materials", "attachments", "discussions"), "資料結構有哪些教材及討論？", "C01"),
])
def test_model_can_select_all_available_data_categories(sections, question, course):
    settings = Settings()
    client = FixtureModel(plan(*sections, course=course), "根據查詢結果回答。")
    result = create_backend(settings, client=client).answer(
        AnswerRequest(question, settings.student_id, settings.reference_time))
    context = json.loads(client.requests[1][0]["content"].split("<course_data>\n")[1].split("\n</course_data>")[0])
    assert [item["tool"] for item in context["tool_results"]] == list(sections)
    if course:
        assert all(row.get("course_id", course) == course for item in context["tool_results"] for row in item["records"])
    assert result.metadata["backend"] == "assistant"
    # Planner, reviewer agent, answerer, reviewer agent.
    assert result.metadata["model_calls"] == 4
    assert [stage["stage"] for stage in result.metadata["stages"]] == [
        "planning", "plan_review", "answering", "answer_review"]
    assert result.metadata["usage"] is None
    assert result.metadata["reasoning_characters"] is None


def test_selected_queries_keep_the_existing_student_visibility_rules(tmp_path):
    import shutil
    import sqlite3
    from tronclass.database import CourseRepository

    path = tmp_path / "student.db"
    shutil.copy2(ROOT / "sample_data" / "course.db", path)
    with sqlite3.connect(path) as con:
        con.execute("INSERT INTO students VALUES ('OTHER', '其他學生秘密')")
        con.execute("INSERT INTO submissions VALUES ('OTHER','C01-HW3',NULL,'其他學生繳交',99,1,NULL)")
        con.execute("INSERT INTO materials(course_id,source,section,content,visibility) VALUES ('C01','','','教師秘密答案','teacher_only')")
        con.execute("UPDATE submissions SET score=9876,score_published=0,score_note='隱藏評語'")
        con.execute("UPDATE student_grade_items SET score=9876,actual_score=9876,score_published=0")
        con.execute("UPDATE student_course_grades SET final_grade=9876,raw_grade=9876,published=0")
    repository = CourseRepository(path)
    for tool in ("submissions", "materials", "student_grade_items", "student_course_grades"):
        rows = repository.course_records("S11200001", "C01", tool)
        text = json.dumps(rows, ensure_ascii=False)
        for secret in ("其他學生繳交", "教師秘密答案", "9876", "隱藏評語"):
            assert secret not in text
        assert rows and all(row["course_id"] == "C01" for row in rows)
        assert repository.course_records("S11200001", "C99", tool) == []


def test_complete_data_query_matches_the_existing_snapshot():
    from tronclass.database import CourseRepository
    repository = CourseRepository(Settings().db_path)
    snapshot = repository.snapshot("S11200001")
    for tool in snapshot.keys() - {"student"}:
        assert repository.course_records("S11200001", None, tool) == snapshot[tool]


def test_planning_failure_does_not_turn_into_a_fake_answer_or_retry():
    client = FixtureModel("{\"calls\":")
    settings = Settings()
    with pytest.raises(ModelError, match="查詢計畫"):
        create_backend(settings, client=client).answer(AnswerRequest(FIRST, settings.student_id, settings.reference_time))
    assert len(client.requests) == 1


APPROVE = '{"verdict": "approve", "issues": []}'


@pytest.mark.review_agent
def test_usage_and_timing_account_for_every_model_request_including_reviews():
    class MeasuredModel(FixtureModel):
        def complete(self, messages, *, response_schema=None):
            completion = super().complete(messages, response_schema=response_schema)
            return Completion(completion.text, completion.model, {
                "usage": {"prompt_tokens": 100, "completion_tokens": 20},
                "finish_reason": "stop", "reasoning_characters": 3,
            })

    client = MeasuredModel(plan("announcements"), APPROVE, DEADLINE, APPROVE)
    settings = Settings()
    result = create_backend(settings, client=client).answer(AnswerRequest(FIRST, settings.student_id, settings.reference_time))
    assert result.metadata["usage"] == {"prompt_tokens": 400, "completion_tokens": 80, "total_tokens": None}
    assert result.metadata["reasoning_characters"] == 12
    assert len(result.metadata["stages"]) == len(client.requests) == 4
    timing = result.metadata["timing"]
    assert timing["model_request_seconds"] >= 0
    assert timing["preparation_seconds"] >= 0
    assert abs(timing["total_seconds"] - timing["model_request_seconds"] - timing["preparation_seconds"]) <= 0.0002


def test_incomplete_plan_stops_before_the_data_query():
    class IncompleteModel(FixtureModel):
        def complete(self, messages, *, response_schema=None):
            completion = super().complete(messages, response_schema=response_schema)
            return Completion(completion.text, completion.model, {"finish_reason": "length"})

    client = IncompleteModel(plan("announcements"))
    settings = Settings()
    with pytest.raises(ModelError, match="查詢計畫未完成"):
        create_backend(settings, client=client).answer(AnswerRequest(FIRST, settings.student_id, settings.reference_time))
    assert len(client.requests) == 1
