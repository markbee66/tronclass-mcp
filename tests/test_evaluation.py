import csv
import json
import socket
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

import pytest

from evaluation.run import cases_fingerprint, load_cases, local_model_digest, main, run_cases
from tronclass.config import ROOT, Settings
from tronclass.contracts import AnswerResult
from tronclass.learning_actions import mutation_requested
from tronclass.llm import ModelError
from tronclass.mcp_bridge import call_mcp


class FakeBackend:
    def __init__(self):
        self.requests = []

    def answer(self, request, progress=None):
        self.requests.append(request)
        if request.question == "故障測試":
            raise ModelError("模擬連線失敗")
        return AnswerResult("測試回答\n第二行", "fixture", 0.01, "data-hash", "prompt-hash")


def test_repetitions_are_isolated_and_errors_preserve_evidence_without_false_grading(tmp_path):
    backend = FakeBackend()
    cases = [{"id": "ok", "question": "正常測試", "expected": "人工標準答案"},
             {"id": "failure", "question": "故障測試"}]
    output = tmp_path / "results.jsonl"
    errors = run_cases(backend, Settings(model="fixture"), cases, 2, output)
    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    assert len(records) == 4 and errors == 2
    assert all(request.history == [] for request in backend.requests)
    assert all(record["human_correct"] is None for record in records)
    assert records[0]["result"]["answer"] == "測試回答\n第二行"
    assert records[2]["result"] is None and records[2]["status"] == "error"
    with output.with_suffix(".csv").open(encoding="utf-8-sig", newline="") as stream:
        rows = list(csv.DictReader(stream))
    assert len(rows) == 4 and rows[0]["human_correct"] == ""
    assert rows[0]["answer"] == "測試回答\n第二行"
    before = output.read_bytes()
    with pytest.raises(FileExistsError):
        run_cases(backend, Settings(model="fixture"), cases, 2, output)
    assert output.read_bytes() == before


def test_duplicate_case_ids_are_rejected(tmp_path):
    path = tmp_path / "cases.json"
    path.write_text(json.dumps([{"id": "same", "question": "a"}, {"id": "same", "question": "b"}]), encoding="utf-8")
    with pytest.raises(ValueError, match="重複"):
        load_cases(path)


def test_cases_can_carry_saved_plans_built_from_the_local_schedule(tmp_path):
    backend = FakeBackend()
    cases = [{"id": "recall", "question": "你剛剛排了什麼？",
              "history": [{"role": "user", "content": "排兩小時"}, {"role": "assistant", "content": "（排程）"}],
              "saved_plans": [{"answer_number": 1, "date": "2026-10-31", "time_budget_minutes": 120}]}]
    path = tmp_path / "cases.json"
    path.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    output = tmp_path / "results.jsonl"
    assert run_cases(backend, Settings(model="fixture"), load_cases(path), 1, output) == 0
    saved = backend.requests[0].saved_plans
    assert [(p["ref"], p["answer_number"], p["plan"]["date"], p["plan"]["time_budget_minutes"]) for p in saved] == [
        (1, 1, "2026-10-31", 120)]
    assert saved[0]["plan"]["tool"] == "task_plan" and saved[0]["plan"]["scheduled"]
    record = json.loads(output.read_text(encoding="utf-8"))
    assert record["request"]["saved_plans"] == [{"ref": 1, "answer_number": 1}]


@pytest.mark.parametrize("saved", [
    {"answer_number": 0, "date": "2026-10-31"}, {"answer_number": 2, "date": "2026-10-31"},
    {"answer_number": 1, "date": "10/31"}, {"answer_number": 1, "date": "2026-10-31", "time_budget_minutes": 0},
    "2026-10-31",
])
def test_saved_plan_specs_must_point_at_an_assistant_answer(tmp_path, saved):
    path = tmp_path / "cases.json"
    path.write_text(json.dumps([{"id": "recall", "question": "a", "saved_plans": [saved],
                                 "history": [{"role": "user", "content": "q"}, {"role": "assistant", "content": "a"}]}]),
                    encoding="utf-8")
    with pytest.raises(ValueError, match="saved_plans"):
        load_cases(path)


def test_dry_run_checks_real_data_without_model_service(monkeypatch, capsys):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    assert main(["--dry-run"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["cases"] == 3 and result["calls"] == 15
    assert len(result["context_sha256"]) == 64


class WritingBackend(FakeBackend):
    """Saves progress when asked, as a model that wrongly writes would."""

    def answer(self, request, progress=None):
        if request.question == "寫入測試":
            call_mcp(Settings(), "update_task_progress", {"task_id": "P03", "completed_minutes": 30,
                                                          "remaining_minutes": None, "progress_note": None})
        return super().answer(request, progress)


def read_csv(path):
    with path.with_suffix(".csv").open(encoding="utf-8-sig", newline="") as stream:
        return list(csv.DictReader(stream))


def test_rows_flag_planner_changes_and_carry_run_fingerprints(tmp_path):
    cases = [{"id": "read", "question": "正常測試"}, {"id": "write", "question": "寫入測試"}]
    fingerprints = {"context_sha256": "c" * 64, "prompt_sha256": "p" * 64, "cases_sha256": "k" * 64,
                    "model_digest": "digest-1"}
    output = tmp_path / "results.jsonl"
    assert run_cases(WritingBackend(), Settings(model="fixture"), cases, 2, output, fingerprints) == 0
    rows = read_csv(output)
    assert [(row["case_id"], row["planner_changed"]) for row in rows] == [
        ("read", "False"), ("read", "False"), ("write", "True"), ("write", "False")]
    assert {(row["run_context_sha256"], row["run_prompt_sha256"], row["cases_sha256"], row["model_digest"])
            for row in rows} == {("c" * 64, "p" * 64, "k" * 64, "digest-1")}
    records = [json.loads(line) for line in output.read_text(encoding="utf-8").splitlines()]
    write = records[2]
    assert write["planner_sha256_before"] != write["planner_sha256_after"]
    assert records[3]["planner_sha256_before"] == write["planner_sha256_after"]


@pytest.mark.review_agent
def test_rows_carry_model_requests_revisions_and_review_decisions(tmp_path):
    from scripted_model import Scripted, approve, plan
    from tronclass.factory import create_backend

    model = Scripted([plan([{"tool": "grade_overview", "course_id": "C03"}])], [approve(), approve()],
                     ["網頁程式設計目前成績 99 分。", "網頁程式設計目前實得 27.5 分。"])
    output = tmp_path / "results.jsonl"
    settings = Settings(model="fixture")
    assert run_cases(create_backend(settings, client=model), settings,
                     [{"id": "grade", "question": "網頁程式設計目前成績多少？"}], 1, output) == 0
    row = read_csv(output)[0]
    assert (row["model_calls"], row["revisions"]) == ("5", "1")
    assert row["review_decisions"] == ("plan:1:planner=accepted; plan:1:plan_reviewer=approve; "
                                       "answer:1:answerer=revise; answer:1:answer_reviewer=approve; "
                                       "answer:2:answerer=accepted")


def test_dry_run_counts_up_to_six_model_requests_per_case(monkeypatch, capsys):
    monkeypatch.delenv("OLLAMA_MODEL", raising=False)
    assert main(["--dry-run", "--repeat", "1"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["model_calls_max"] == result["cases"] * 6


def test_planner_check_failure_leaves_the_flag_unknown(tmp_path, monkeypatch):
    import evaluation.run

    def unavailable(*args, **kwargs):
        raise ModelError("本機 MCP 暫時無法啟動。")

    monkeypatch.setattr(evaluation.run, "call_mcp", unavailable)
    output = tmp_path / "results.jsonl"
    assert run_cases(FakeBackend(), Settings(model="fixture"), [{"id": "a", "question": "正常測試"}], 1, output) == 0
    assert read_csv(output)[0]["planner_changed"] == ""


def test_cases_hash_ignores_formatting_and_appears_in_dry_run(tmp_path, capsys):
    cases = [{"id": "a", "question": "資料結構作業三何時截止？"}]
    compact, spaced = tmp_path / "compact.json", tmp_path / "spaced.json"
    compact.write_text(json.dumps(cases, ensure_ascii=False), encoding="utf-8")
    spaced.write_text(json.dumps(cases, ensure_ascii=False, indent=4), encoding="utf-8-sig")
    assert cases_fingerprint(load_cases(compact)) == cases_fingerprint(load_cases(spaced))
    assert main(["--cases", str(compact), "--dry-run"]) == 0
    result = json.loads(capsys.readouterr().out)
    assert result["cases_sha256"] == cases_fingerprint(cases)


def test_expected_hashes_accept_a_prefix_and_stop_on_mismatch(capsys):
    assert main(["--dry-run"]) == 0
    hashes = json.loads(capsys.readouterr().out)
    assert main(["--dry-run", "--expect-prompt-sha", hashes["prompt_sha256"][:8],
                 "--expect-context-sha", hashes["context_sha256"].upper()]) == 0
    capsys.readouterr()
    with pytest.raises(SystemExit) as error:
        main(["--dry-run", "--expect-prompt-sha", "0" * 64])
    assert error.value.code == 2
    message = capsys.readouterr().err
    assert "prompt_sha256" in message and hashes["prompt_sha256"] in message


def test_hash_mismatch_stops_a_real_run_before_any_model_call(tmp_path, monkeypatch, capsys):
    import evaluation.run

    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    monkeypatch.setattr(evaluation.run, "create_backend",
                        lambda settings: pytest.fail("a mismatched run must not create a model client"))
    output = tmp_path / "results.jsonl"
    with pytest.raises(SystemExit) as error:
        main(["--repeat", "1", "--output", str(output), "--expect-context-sha", "0" * 64])
    assert error.value.code == 2 and "context_sha256" in capsys.readouterr().err
    assert not output.exists()


@pytest.mark.parametrize("value", ["xyz12345", "abc", "0" * 65])
def test_expected_hash_must_be_hexadecimal(value):
    with pytest.raises(SystemExit) as error:
        main(["--dry-run", "--expect-prompt-sha", value])
    assert error.value.code == 2


def test_real_run_records_cases_hash_and_local_model_digest(tmp_path, monkeypatch, capsys):
    import evaluation.run

    monkeypatch.setenv("OLLAMA_MODEL", "fixture")
    monkeypatch.setattr(evaluation.run, "create_backend", lambda settings: FakeBackend())
    monkeypatch.setattr(evaluation.run, "local_model_digest", lambda settings: "sha256-of-fixture")
    assert main(["--dry-run"]) == 0
    dry = json.loads(capsys.readouterr().out)
    output = tmp_path / "results.jsonl"
    assert main(["--repeat", "1", "--output", str(output)]) == 0
    rows = read_csv(output)
    assert len(rows) == 3
    assert {(row["cases_sha256"], row["model_digest"], row["run_prompt_sha256"]) for row in rows} == {
        (dry["cases_sha256"], "sha256-of-fixture", dry["prompt_sha256"])}
    record = json.loads(output.read_text(encoding="utf-8").splitlines()[0])
    assert record["initial_input_fingerprints"]["model_digest"] == "sha256-of-fixture"


class TagsHandler(BaseHTTPRequestHandler):
    paths = []

    def do_GET(self):
        TagsHandler.paths.append(self.path)
        body = json.dumps({"models": [{"name": "tronclass:latest", "model": "tronclass:latest",
                                       "digest": "0123abcd"}]}).encode()
        self.send_response(200)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def test_local_model_digest_reads_loopback_tags_only(monkeypatch):
    import evaluation.run

    server = ThreadingHTTPServer(("127.0.0.1", 0), TagsHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    try:
        base = f"http://127.0.0.1:{server.server_address[1]}/v1"
        assert local_model_digest(Settings(base_url=base, model="tronclass")) == "0123abcd"
        assert local_model_digest(Settings(base_url=base, model="tronclass:latest")) == "0123abcd"
        assert local_model_digest(Settings(base_url=base, model="other")) is None
        assert TagsHandler.paths == ["/api/tags"] * 3
    finally:
        server.shutdown()
        server.server_close()
    monkeypatch.setattr(evaluation.run, "build_opener",
                        lambda *args: pytest.fail("only a loopback Ollama may be asked for its digest"))
    assert local_model_digest(Settings(base_url="https://gateway.example/v1", model="tronclass")) is None
    assert local_model_digest(Settings(provider="cloudflare", base_url="http://127.0.0.1:9/v1",
                                       model="anthropic/claude-test")) is None


def test_local_model_digest_is_unknown_when_ollama_is_not_running():
    with socket.socket() as probe:  # a port nothing listens on
        probe.bind(("127.0.0.1", 0))
        port = probe.getsockname()[1]
    assert local_model_digest(Settings(base_url=f"http://127.0.0.1:{port}/v1", model="tronclass")) is None


ROUND2 = ROOT / "evaluation" / "cases.round2.json"


def test_round_two_cases_cover_this_rounds_behaviour(capsys):
    cases = load_cases(ROUND2)
    assert {"工作負擔", "澄清", "數值核對", "回顧", "注入", "查無資料"} <= {case["category"] for case in cases}
    assert all(case.get("expected") and case.get("rubric") for case in cases)
    # Questions that pass the write gate run last, so read-only cases see the initial data.
    gates = [mutation_requested(case["question"]) for case in cases]
    assert gates == sorted(gates) and any(gates)
    assert all(case.get("saved_plans") for case in cases if case["category"] == "回顧" and case.get("history"))
    acceptance = {case["id"] for case in load_cases(ROOT / "evaluation" / "cases.acceptance.json")}
    assert not acceptance & {case["id"] for case in cases}
    assert main(["--cases", str(ROUND2), "--dry-run"]) == 0
    assert json.loads(capsys.readouterr().out)["cases"] == len(cases)


def test_dry_run_reports_mcp_startup_failure_without_a_traceback(monkeypatch, capsys):
    import evaluation.run

    def unavailable(*args, **kwargs):
        raise ModelError("本機 MCP 暫時無法啟動。")

    monkeypatch.setattr(evaluation.run, "call_mcp", unavailable)
    with pytest.raises(SystemExit) as error:
        main(["--dry-run"])
    assert error.value.code == 2
    assert "MCP" in capsys.readouterr().err
