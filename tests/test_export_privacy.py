import json
from dataclasses import asdict

from evaluation.run import run_cases
from tests.test_evaluation import FakeBackend
from tests.test_system1 import RecordingClient
from tronclass.config import Settings
from tronclass.contracts import AnswerRequest
from tronclass.export_privacy import connection_label
from tronclass.system1 import System1Assistant


def test_connection_label_has_no_host_or_path():
    assert connection_label("https://private-endpoint.invalid/v1") == "remote_https"
    assert connection_label("http://127.0.0.1:11434/v1") == "local_http"
    assert connection_label("") == "not_configured"


def test_conversation_result_does_not_export_endpoint_or_key(monkeypatch):
    endpoint = "https://private-endpoint.invalid/v1"
    monkeypatch.setenv("OLLAMA_API_KEY", "do-not-export-key")
    settings = Settings(base_url=endpoint, model="fixture")
    result = System1Assistant(settings, client=RecordingClient()).answer(
        AnswerRequest("fixture", settings.student_id, settings.reference_time))
    text = json.dumps(asdict(result))
    assert endpoint not in text and "private-endpoint" not in text and "do-not-export-key" not in text
    assert result.metadata["connection"] == "remote_https"


def test_evaluation_jsonl_and_csv_do_not_export_endpoint_or_private_paths(tmp_path):
    endpoint = "https://private-endpoint.invalid/v1"
    settings = Settings(base_url=endpoint, model="fixture", db_path=tmp_path / "private" / "course.db")
    target = tmp_path / "run.jsonl"
    run_cases(FakeBackend(), settings, [{"id":"fixture","question":"fixture"}], 1, target)
    for path in (target, target.with_suffix(".csv")):
        text = path.read_text(encoding="utf-8-sig")
        assert "private-endpoint" not in text and str(tmp_path) not in text
        assert "remote_https" in text


def test_collaboration_log_operation_log_and_tool_errors_stay_free_of_connection_and_paths(tmp_path, monkeypatch):
    import shutil
    from tests.test_evidence_checks import FailingHost
    from tronclass.factory import create_backend
    from tronclass.llm import Completion
    from tronclass.mcp_bridge import call_mcp

    endpoint, key, note = "https://private-endpoint.invalid/v1", "do-not-export-key", "私人筆記不外流"
    monkeypatch.setenv("OLLAMA_API_KEY", key)
    db = tmp_path / "private" / "course.db"
    db.parent.mkdir()
    shutil.copy(Settings().db_path, db)
    settings = Settings(base_url=endpoint, model="fixture", db_path=db)

    class Model:
        def complete(self, messages, *, response_schema=None):
            if response_schema:
                return Completion(json.dumps({
                    "calls": [{"tool": "grade_overview", "course_id": "C03"}], "reply": "", "focus_action": "clear",
                    "focus": {"candidates": [], "confirmed": False},
                    "actions": [{"tool": "update_task_progress", "arguments": {
                        "task_id": "P01", "completed_minutes": 30, "remaining_minutes": None, "progress_note": note}}]},
                    ensure_ascii=False), "fixture", {})
            return Completion("不應呼叫", "fixture", {})

    with FailingHost(settings) as host:
        result = create_backend(settings, client=Model(), mcp_host=host).answer(AnswerRequest(
            f"請幫我更新整理小組報告資料的進度，已做30分鐘，剩餘工作說明：{note}", settings.student_id,
            settings.reference_time))
    assert result.metadata["route"] == "tool_failure"
    exported = json.dumps({"collaboration": result.metadata["collaboration"], "evidence": result.metadata["evidence"],
                           "answer": result.answer}, ensure_ascii=False)
    log = json.dumps(call_mcp(settings, "operation_log", {})[0], ensure_ascii=False)
    for text in (exported, log):
        for secret in (endpoint, "private-endpoint", key, str(tmp_path), str(db)):
            assert secret not in text
    assert note not in log and note not in json.dumps(result.metadata["collaboration"], ensure_ascii=False)
    assert "progress_note" in log  # the field name is kept, its content is not


def test_evaluation_settings_use_only_file_names(tmp_path):
    settings = Settings(model="fixture", db_path=tmp_path / "private" / "course.db")
    target = tmp_path / "private-settings.jsonl"
    run_cases(FakeBackend(), settings, [{"id":"fixture","question":"fixture"}], 1, target)
    record = json.loads(target.read_text(encoding="utf-8"))
    assert record["settings"]["db_path"] == "course.db"
    assert record["settings"]["prompt_path"] == "system1.txt"
    assert "base_url" not in record["settings"]
