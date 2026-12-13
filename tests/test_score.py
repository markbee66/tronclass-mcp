import csv

import pytest

from evaluation.run import CSV_FIELDS
from evaluation.score import load_rows, main, report


def write_csv(path, rows, fields=CSV_FIELDS):
    with path.open("w", encoding="utf-8-sig", newline="") as stream:
        writer = csv.DictWriter(stream, fieldnames=fields)
        writer.writeheader()
        for row in rows:
            writer.writerow({field: row.get(field, "") for field in fields})
    return path


def row(case_id, repetition, grade="", status="ok", **extra):
    base = {"run_id": "run-1", "case_id": case_id, "repetition": repetition, "status": status,
            "human_correct": grade, "category": "類別" + case_id, "requested_model": "model-a", "model": "model-a",
            "thinking": "default", "provider": "ollama", "cases_sha256": "k" * 64, "model_digest": "",
            "run_context_sha256": "c" * 64, "run_prompt_sha256": "p" * 64, "model_called": "True",
            "elapsed_seconds": "1", "planner_changed": "False"}
    return {**base, **extra}


GRADED = [
    row("A", 1, "correct"), row("A", 2, "correct"), row("A", 3, "partial"),
    row("A", 4, status="error", elapsed_seconds="30"), row("A", 5, "incorrect"),
    row("B", 1, "undecidable"), row("B", 2, ""), row("B", 3, "correct"),
]


def test_accuracy_counts_only_judged_valid_answers(tmp_path):
    text = report(load_rows(write_csv(tmp_path / "graded.csv", GRADED)), "graded.csv")
    assert "| 執行錯誤（不計入分母） | 1 |" in text
    assert "| 有效回答 | 7 |" in text
    assert "正確率：3 / 5 = 60.0%" in text  # correct ÷ (correct + partial + incorrect)
    assert "| 無法判斷 | 1 |" in text and "| 未判分 | 1 |" in text
    assert "尚有 1 筆未判分" in text
    assert "| A | 類別A | ✓ | ✓ | △ | E | ✗ | 2 / 4 |" in text
    assert "| B | 類別B | ? | — | ✓ |  |  | 1 / 1 |" in text


def test_chinese_grade_words_are_accepted(tmp_path):
    rows = [row("A", 1, "正確"), row("A", 2, "部分正確"), row("A", 3, "錯誤"), row("A", 4, "無法判斷"),
            row("A", 5, " Correct ")]
    text = report(load_rows(write_csv(tmp_path / "graded.csv", rows)), "graded.csv")
    assert "| A | 類別A | ✓ | △ | ✗ | ? | ✓ | 2 / 4 |" in text


def test_unknown_grade_names_the_row(tmp_path):
    path = write_csv(tmp_path / "graded.csv", [row("A", 1, "correct"), row("B", 2, "maybe")])
    with pytest.raises(ValueError, match="B.*2.*maybe"):
        load_rows(path)


def test_missing_required_columns_are_rejected(tmp_path):
    path = write_csv(tmp_path / "graded.csv", [{"case_id": "A"}], fields=["case_id", "answer"])
    with pytest.raises(ValueError, match="human_correct"):
        load_rows(path)


def test_latency_uses_successful_rows_with_median_and_nearest_rank_p90(tmp_path):
    rows = [row("A", n, "correct", elapsed_seconds=str(n), model_request_seconds=str(n / 2),
                preparation_seconds="0.25", query_tools_seconds="" if n % 2 else "0.01") for n in range(1, 11)]
    rows.append(row("B", 1, status="error", elapsed_seconds="99"))
    text = report(load_rows(write_csv(tmp_path / "graded.csv", rows)), "graded.csv")
    assert "| 總計（client） | 10 | 5.50 | 9.00 |" in text
    assert "| 模型往返 | 10 | 2.75 | 4.50 |" in text
    assert "| 準備 | 10 | 0.25 | 0.25 |" in text
    assert "| 查詢工具 | 5 | 0.01 | 0.01 |" in text
    assert "| 寫入 | 0 | — | — |" in text


def test_tokens_count_only_reported_usage_for_model_answers(tmp_path):
    rows = [row("A", 1, "correct", prompt_tokens="1000", completion_tokens="200"),
            row("A", 2, "correct", prompt_tokens="3000", completion_tokens="400"),
            row("A", 3, "correct"),  # the service did not report usage
            row("G", 1, "correct", model_called="False")]  # greeting fast path: no model, no usage
    text = report(load_rows(write_csv(tmp_path / "graded.csv", rows)), "graded.csv")
    assert "| 呼叫模型的回答 | 3 |" in text
    assert "| 服務有回報用量 | 2 |" in text and "| 服務未回報用量 | 1 |" in text
    assert "| prompt tokens | 4000 | 2000 |" in text
    assert "| completion tokens | 600 | 300 |" in text


def test_report_shows_run_conditions_and_warns_about_mixed_runs(tmp_path):
    rows = [row("A", 1, "correct"), row("A", 2, "correct", requested_model="model-b", run_id="run-2")]
    text = report(load_rows(write_csv(tmp_path / "graded.csv", rows)), "graded.csv")
    assert "k" * 64 in text and "p" * 64 in text and "c" * 64 in text
    assert "未知" in text  # blank model digest stays unknown, never invented
    assert "混有" in text and "model-a" in text and "model-b" in text


def test_planner_changes_are_listed_per_case(tmp_path):
    rows = [row("A", 1, "correct", planner_changed="True"), row("A", 2, "correct"),
            row("B", 1, "correct", planner_changed="")]
    text = report(load_rows(write_csv(tmp_path / "graded.csv", rows)), "graded.csv")
    assert "| A | 1 / 2 |" in text
    assert "| B | 0 / 0 |" in text


def test_older_csv_without_new_columns_still_scores(tmp_path):
    old = [f for f in CSV_FIELDS if f not in {"planner_changed", "cases_sha256", "model_digest",
                                               "run_context_sha256", "run_prompt_sha256", "query_tools_seconds"}]
    text = report(load_rows(write_csv(tmp_path / "old.csv", [row("A", 1, "correct")], fields=old)), "old.csv")
    assert "正確率：1 / 1 = 100.0%" in text


def test_review_notes_are_listed(tmp_path):
    rows = [row("A", 1, "partial", review_notes="漏了 A04 | 更正時間"), row("A", 2, "correct")]
    text = report(load_rows(write_csv(tmp_path / "graded.csv", rows)), "graded.csv")
    assert "A 第 1 次（△）：漏了 A04 \\| 更正時間" in text


def test_cli_prints_or_writes_a_new_file_only(tmp_path, capsys):
    path = write_csv(tmp_path / "graded.csv", GRADED)
    assert main([str(path)]) == 0
    assert "正確率：3 / 5" in capsys.readouterr().out
    output = tmp_path / "report.md"
    assert main([str(path), "--output", str(output)]) == 0
    assert "正確率：3 / 5" in output.read_text(encoding="utf-8")
    before = output.read_bytes()
    with pytest.raises(SystemExit) as error:
        main([str(path), "--output", str(output)])
    assert error.value.code == 2 and output.read_bytes() == before
    with pytest.raises(SystemExit) as error:
        main([str(tmp_path / "missing.csv")])
    assert error.value.code == 2
