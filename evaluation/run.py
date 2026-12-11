"""python -m evaluation.run --cases evaluation/cases.example.json --repeat 5"""

import argparse
import csv
import json
import re
import time
from dataclasses import asdict
from datetime import date, datetime, timezone
from pathlib import Path
from urllib.parse import urlparse
from urllib.request import Request, build_opener
from uuid import uuid4

from tronclass.config import ROOT, Settings
from tronclass.assistant import prompt_fingerprint
from tronclass.contracts import AnswerRequest
from tronclass.database import CourseRepository, DataError, serialize_snapshot
from tronclass.factory import create_backend
from tronclass.fingerprints import sha256
from tronclass.export_privacy import connection_label, export_settings
from tronclass.llm import ModelError, NoRedirect
from tronclass.mcp_bridge import call_mcp
from tronclass.system1 import is_pure_greeting

CSV_FIELDS = ["run_id", "case_id", "repetition", "timestamp", "question", "expected", "category", "provider",
              "answer", "status", "error", "elapsed_seconds", "model", "requested_model", "temperature",
              "seed", "max_tokens", "connection", "reference_time", "context_sha256", "prompt_sha256",
              "finish_reason", "route", "model_called", "thinking", "preparation_seconds",
              "model_request_seconds", "context_tools_seconds", "query_tools_seconds", "write_seconds",
              "prompt_tokens", "completion_tokens", "reasoning_characters",
              # Model requests actually made, revisions handed back, and each review step's decision.
              "model_calls", "revisions", "review_decisions",
              # Run conditions, the same on every row, so a graded CSV is self-describing.
              "run_context_sha256", "run_prompt_sha256", "cases_sha256", "model_digest",
              "planner_changed", "human_correct", "review_notes"]
MAX_MODEL_CALLS = 6
# What the dry-run prints and --expect-*-sha checks; computed before any model call.
EXPECTABLE = {"prompt": "prompt_sha256", "context": "context_sha256"}
LOOPBACK = {"localhost", "127.0.0.1", "::1"}


def sha_prefix(value):
    """A full SHA-256 or at least its first 8 hex digits, as copied from a dry-run."""
    if not re.fullmatch(r"[0-9a-fA-F]{8,64}", value):
        raise argparse.ArgumentTypeError("需為 dry-run 輸出的 SHA-256（至少前 8 碼十六進位）。")
    return value.lower()


def check_expected(hashes, expected):
    for name, key in EXPECTABLE.items():
        want = expected.get(name)
        if want and not hashes[key].startswith(want):
            raise ValueError(f"{key} 與預期不符：預期 {want}，實際 {hashes[key]}。題組資料或提示已變更"
                             "（或規劃資料庫不是全新的），結果不能與先前直接比較；確認原因後再更新預期值。")


def cases_fingerprint(cases):
    """Content, not file bytes: indentation, BOM and line endings do not change it."""
    return sha256(serialize_snapshot(cases))


def local_model_digest(settings, timeout=5.0):
    """The installed model's digest from a loopback Ollama's /api/tags; None when remote or unknown.

    Remote connections are never asked: the gateway exposes only /v1, and its
    model is fixed by the developer, so its digest is recorded on that machine.
    """
    if settings.provider != "ollama" or urlparse(settings.base_url).hostname not in LOOPBACK:
        return None
    root = settings.base_url.rstrip("/").removesuffix("/v1")
    names = {settings.model} if ":" in settings.model else {settings.model, settings.model + ":latest"}
    try:
        with build_opener(NoRedirect()).open(Request(root + "/api/tags"), timeout=timeout) as response:
            models = json.load(response).get("models") or []
    except (OSError, ValueError, AttributeError):
        return None
    for model in models:
        if isinstance(model, dict) and (model.get("name") in names or model.get("model") in names):
            return model.get("digest") if isinstance(model.get("digest"), str) else None
    return None


def planner_fingerprint(settings):
    """The saved planner state, to show whether an answer changed it; None when it cannot be read."""
    try:
        state, _ = call_mcp(settings, "planning_state")
    except (ModelError, DataError, OSError, ValueError):
        return None
    return sha256(serialize_snapshot(state))


def load_cases(path: Path):
    cases = json.loads(path.read_text(encoding="utf-8-sig"))
    if not isinstance(cases, list) or not cases:
        raise ValueError("測試題需為非空 JSON 陣列。")
    ids = set()
    for case in cases:
        if not isinstance(case, dict) or not isinstance(case.get("id"), str) or not case["id"].strip():
            raise ValueError("每題需提供非空的字串 id。")
        if not isinstance(case.get("question"), str) or not case["question"].strip():
            raise ValueError(f"{case['id']} 需提供非空問題。")
        if case["id"] in ids:
            raise ValueError(f"測試題 id 重複：{case['id']}")
        ids.add(case["id"])
        history = case.get("history", [])
        if not isinstance(history, list) or any(
            not isinstance(m, dict) or m.get("role") not in {"user", "assistant"}
            or not isinstance(m.get("content"), str) for m in history
        ):
            raise ValueError(f"{case['id']} 的 history 需為 user/assistant 文字訊息陣列。")
        answers = sum(message["role"] == "assistant" for message in history)
        specs = case.get("saved_plans", [])
        if not isinstance(specs, list) or not all(valid_plan_spec(spec, answers) for spec in specs):
            raise ValueError(f"{case['id']} 的 saved_plans 需列出 answer_number（history 中第幾則回答）、"
                             "YYYY-MM-DD 的 date，以及可省略的正整數 time_budget_minutes。")
    return cases


def valid_plan_spec(spec, answers):
    if not isinstance(spec, dict) or not {"answer_number", "date"} <= spec.keys() <= {
            "answer_number", "date", "time_budget_minutes"}:
        return False
    number, budget = spec["answer_number"], spec.get("time_budget_minutes")
    try:
        date.fromisoformat(spec["date"])
    except (TypeError, ValueError):
        return False
    return (type(number) is int and 1 <= number <= answers and len(spec["date"]) == 10
            and (budget is None or (type(budget) is int and budget > 0)))


def materialize_saved_plans(settings, specs):
    """A case's earlier schedules, built from the local data the same way the chat saved them."""
    plans = []
    for spec in sorted(specs, key=lambda spec: spec["answer_number"]):
        call = {"tool": "task_plan", "course_id": None, "date": spec["date"],
                "time_budget_minutes": spec.get("time_budget_minutes")}
        data, _ = call_mcp(settings, "task_plan", {key: value for key, value in call.items() if key != "tool"})
        plans.append({"ref": len(plans) + 1, "answer_number": spec["answer_number"], "saved_at": None,
                      "plan": {**call, **data}})
    return plans


def run_cases(backend, settings, cases, repeat, output: Path, input_fingerprints=None):
    """Flush each result immediately; never turn model/network errors into answers.

    Each repetition starts from the case's own history. Human grading is separate
    from execution status, so a successful HTTP response is never called correct.
    """
    output.parent.mkdir(parents=True, exist_ok=True)
    run_id = str(uuid4())
    csv_path = output.with_suffix(".csv")
    if output.exists() or csv_path.exists():
        raise FileExistsError(f"輸出已存在，請指定新的檔名：{output} / {csv_path}")
    fields = CSV_FIELDS
    fingerprints = input_fingerprints or {}
    failures = 0
    # Exclusive creation protects existing evidence from accidental overwrite.
    with output.open("x", encoding="utf-8") as log, csv_path.open("x", encoding="utf-8-sig", newline="") as csv_file:
        writer = csv.DictWriter(csv_file, fieldnames=fields)
        writer.writeheader()
        for case in cases:
            plans = materialize_saved_plans(settings, case.get("saved_plans", []))
            planner_before = planner_fingerprint(settings)
            for repetition in range(1, repeat + 1):
                request = AnswerRequest(case["question"], settings.student_id, settings.reference_time,
                                        history=case.get("history", []), saved_plans=plans)
                stored_request = {**asdict(request), "saved_plans": [
                    {"ref": saved["ref"], "answer_number": saved["answer_number"]} for saved in plans]}
                record = {
                    "run_id": run_id, "case_id": case["id"], "repetition": repetition,
                    "timestamp": datetime.now(timezone.utc).isoformat(), "case": case, "request": stored_request,
                    "settings": export_settings(settings),
                    "human_correct": None, "review_notes": "", "status": "ok", "error": "", "result": None,
                    "initial_input_fingerprints": fingerprints,
                }
                started = time.perf_counter()
                try:
                    record["result"] = asdict(backend.answer(request))
                except (ModelError, DataError, ValueError, OSError) as exc:
                    record["status"] = "error"
                    record["error"] = str(exc)
                    failures += 1
                record["elapsed_seconds"] = round(time.perf_counter() - started, 3)
                # Measured outside the answer's timing; shows a write even when the answer denies one.
                planner_after = planner_fingerprint(settings)
                record["planner_sha256_before"], record["planner_sha256_after"] = planner_before, planner_after
                changed = None if None in (planner_before, planner_after) else planner_before != planner_after
                planner_before = planner_after
                log.write(json.dumps(record, ensure_ascii=False) + "\n")
                log.flush()
                result = record["result"] or {}
                metadata = result.get("metadata", {})
                timing = metadata.get("timing") or {}
                usage = metadata.get("usage") if isinstance(metadata.get("usage"), dict) else {}
                flat = {
                    **{k: record.get(k, "") for k in fields},
                    "question": case["question"], "expected": case.get("expected", ""),
                    "category": case.get("category", ""), "answer": result.get("answer", ""),
                    "model": result.get("model", ""), "requested_model": settings.model,
                    "provider": settings.provider,
                    "temperature": settings.temperature, "seed": settings.seed if settings.provider == "ollama" else None,
                    "max_tokens": settings.max_tokens,
                    "connection": connection_label(settings.base_url), "reference_time": settings.reference_time,
                    "context_sha256": result.get("context_sha256", ""),
                    "prompt_sha256": result.get("prompt_sha256", ""),
                    "finish_reason": metadata.get("finish_reason", ""),
                    # Blank means unknown or not applicable; never a measured zero.
                    "route": metadata.get("route", ""), "model_called": metadata.get("model_called", ""),
                    "thinking": settings.thinking,
                    "preparation_seconds": timing.get("preparation_seconds"),
                    "model_request_seconds": timing.get("model_request_seconds"),
                    # Parts of the preparation time; blank for System 1 or a role that did not run.
                    "context_tools_seconds": timing.get("context_tools_seconds"),
                    "query_tools_seconds": timing.get("query_tools_seconds"),
                    "write_seconds": timing.get("write_seconds"),
                    "prompt_tokens": usage.get("prompt_tokens"),
                    "completion_tokens": usage.get("completion_tokens"),
                    "reasoning_characters": metadata.get("reasoning_characters"),
                    "model_calls": metadata.get("model_calls"), "revisions": metadata.get("revisions"),
                    # stage:attempt:role=decision for each handoff, e.g. "answer:1:answerer=revise".
                    "review_decisions": "; ".join(
                        f"{item['stage']}:{item['attempt']}:{item['role']}={item['decision']}"
                        for item in metadata.get("handoffs") or []),
                    "run_context_sha256": fingerprints.get("context_sha256"),
                    "run_prompt_sha256": fingerprints.get("prompt_sha256"),
                    "cases_sha256": fingerprints.get("cases_sha256"),
                    "model_digest": fingerprints.get("model_digest"),
                    "planner_changed": changed,
                }
                writer.writerow(flat)
                csv_file.flush()
                print(f"{case['id']} {repetition}/{repeat}: {record['status']}", flush=True)
    return failures


def main(argv=None):
    parser = argparse.ArgumentParser(description="Run the same question-answering entrypoint as Streamlit.")
    parser.add_argument("--cases", type=Path, default=ROOT / "evaluation" / "cases.example.json")
    parser.add_argument("--repeat", type=int, default=5)
    parser.add_argument("--output", type=Path)
    parser.add_argument("--dry-run", action="store_true", help="Validate cases/data/prompt without calling a model")
    for name, key in EXPECTABLE.items():
        parser.add_argument(f"--expect-{name}-sha", type=sha_prefix, metavar="SHA256",
                            help=f"Stop before any model call unless {key} starts with this value")
    args = parser.parse_args(argv)
    if args.repeat < 1:
        parser.error("--repeat 必須大於零。")
    if args.output and args.output.suffix != ".jsonl":
        parser.error("--output 必須使用 .jsonl 副檔名。")
    try:
        settings = Settings.from_env()
        cases = load_cases(args.cases)
        planner, _ = call_mcp(settings, "planning_state")
        hashes = {
            "context_sha256": sha256(serialize_snapshot({
                "courses": CourseRepository(settings.db_path).snapshot(settings.student_id), "planner": planner})),
            "prompt_sha256": prompt_fingerprint(settings),
            "cases_sha256": cases_fingerprint(cases),
        }
        check_expected(hashes, {name: getattr(args, f"expect_{name}_sha") for name in EXPECTABLE})
        if args.dry_run:
            print(json.dumps({"cases": len(cases), "repeat": args.repeat,
                              "calls": len(cases) * args.repeat,
                              "model_calls": None,
                              "model_calls_min": sum(not is_pure_greeting(c["question"], c.get("history", []))
                                                     for c in cases) * args.repeat,
                              # Planner and answerer, a reviewer request for each, and at most one
                              # revision of each: six requests per case at most.
                              "model_calls_max": sum(not is_pure_greeting(c["question"], c.get("history", []))
                                                     for c in cases) * args.repeat * MAX_MODEL_CALLS, **hashes}, ensure_ascii=False, indent=2))
            return 0
        if not settings.model:
            raise ValueError("請先設定 OLLAMA_MODEL 或 CLOUDFLARE_MODEL，指定所選服務的模型名稱。")
        output = args.output or ROOT / "results" / f"assistant_{datetime.now(timezone.utc):%Y%m%dT%H%M%S}_{uuid4().hex[:8]}.jsonl"
        hashes["model_digest"] = local_model_digest(settings)
        failures = run_cases(create_backend(settings), settings, cases, args.repeat, output, hashes)
        print(f"Saved: {output}\nSaved: {output.with_suffix('.csv')}\nExecution errors: {failures}")
        return 1 if failures else 0
    except (DataError, ModelError, ValueError, OSError) as exc:
        parser.exit(2, f"設定或輸出錯誤：{exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
