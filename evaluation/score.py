"""python -m evaluation.score results/assistant_….csv --output report.md

Summarizes a human-graded evaluation CSV as Markdown. Grading stays human:
this only counts what the grader wrote in human_correct. Execution errors are
reported separately and never enter the accuracy denominator.
"""

import argparse
import csv
import math
import statistics
import sys
from collections import Counter, defaultdict
from pathlib import Path

GRADES = {"correct": "correct", "正確": "correct", "partial": "partial", "部分正確": "partial",
          "incorrect": "incorrect", "錯誤": "incorrect", "undecidable": "undecidable", "無法判斷": "undecidable"}
MARKS = {"correct": "✓", "partial": "△", "incorrect": "✗", "undecidable": "?", None: "—"}
REQUIRED = {"case_id", "repetition", "status", "human_correct"}
CONDITIONS = [("run_id", "run_id"), ("要求的模型", "requested_model"), ("服務回報的模型", "model"),
              ("模型 digest", "model_digest"), ("服務", "provider"), ("思考模式", "thinking"),
              ("題組 hash", "cases_sha256"), ("資料 hash（執行前）", "run_context_sha256"),
              ("提示 hash", "run_prompt_sha256")]
TIMINGS = [("總計（client）", "elapsed_seconds"), ("模型往返", "model_request_seconds"),
           ("準備", "preparation_seconds"), ("讀取工具", "context_tools_seconds"),
           ("查詢工具", "query_tools_seconds"), ("寫入", "write_seconds")]


def number(value, where):
    if value in (None, ""):
        return None
    try:
        return float(value)
    except ValueError:
        raise ValueError(f"{where} 的數值無法讀取：{value!r}") from None


def load_rows(path: Path):
    with Path(path).open(encoding="utf-8-sig", newline="") as stream:
        reader = csv.DictReader(stream)
        missing = REQUIRED - set(reader.fieldnames or [])
        if missing:
            raise ValueError(f"缺少欄位：{', '.join(sorted(missing))}。請使用 evaluation.run 產生的 CSV。")
        rows = []
        for raw in reader:
            where = f"{raw['case_id']} 第 {raw['repetition']} 次"
            grade = (raw.get("human_correct") or "").strip()
            if grade and grade.casefold() not in GRADES:
                raise ValueError(f"{where} 的 human_correct 為 {grade!r}；只接受 correct、partial、incorrect、"
                                 "undecidable（或 正確、部分正確、錯誤、無法判斷），未判分請留空。")
            if not (raw.get("repetition") or "").strip().isdigit():
                raise ValueError(f"{raw['case_id']} 的 repetition 不是正整數：{raw.get('repetition')!r}")
            rows.append({**raw, "repetition": int(raw["repetition"]),
                         "grade": GRADES.get(grade.casefold()),
                         "failed": raw.get("status") != "ok",
                         **{key: number(raw.get(key), where) for _, key in TIMINGS},
                         "prompt_tokens": number(raw.get("prompt_tokens"), where),
                         "completion_tokens": number(raw.get("completion_tokens"), where)})
    if not rows:
        raise ValueError("CSV 沒有任何結果列。")
    return rows


def cell(value):
    return str(value).replace("|", "\\|").replace("\r", " ").replace("\n", " ")


def seconds(value):
    return "—" if value is None else f"{value:.2f}"


def p90(values):
    """Nearest rank: the smallest value with at least 90% of values at or below it."""
    ordered = sorted(values)
    return ordered[math.ceil(0.9 * len(ordered)) - 1]


def judged(rows):
    counts = Counter(row["grade"] for row in rows if not row["failed"])
    return counts["correct"], counts["correct"] + counts["partial"] + counts["incorrect"]


def ratio(correct, total):
    return f"{correct} / {total}" + (f" = {correct / total:.1%}" if total else "")


def report(rows, source):
    valid = [row for row in rows if not row["failed"]]
    counts = Counter(row["grade"] for row in valid)
    correct, total = judged(rows)
    repeats = max(row["repetition"] for row in rows)
    cases = defaultdict(list)
    for row in rows:
        cases[row["case_id"]].append(row)
    lines = [f"# 驗證結果：{source}", "", "## 執行條件", "", "| 項目 | 值 |", "|---|---|"]
    mixed = []
    for label, key in CONDITIONS:
        values = sorted({row.get(key) or "" for row in rows})
        if len(values) > 1:
            mixed.append(label)
        shown = "、".join(value or "未知" for value in values)
        lines.append(f"| {label} | {cell(shown)} |")
    lines.append(f"| 題數與次數 | {len(cases)} 題，每題最多 {repeats} 次，共 {len(rows)} 筆 |")
    if mixed:
        lines += ["", f"**此檔混有不同的{'、'.join(mixed)}，不是同條件的結果，正確率不能直接合併比較。**"]
    lines += ["", "## 總結", "", "| 項目 | 筆數 |", "|---|---|",
              f"| 執行錯誤（不計入分母） | {len(rows) - len(valid)} |", f"| 有效回答 | {len(valid)} |",
              f"| 正確 | {counts['correct']} |", f"| 部分正確 | {counts['partial']} |",
              f"| 錯誤 | {counts['incorrect']} |", f"| 無法判斷 | {counts['undecidable']} |",
              f"| 未判分 | {counts[None]} |", "",
              f"正確率：{ratio(correct, total)}（正確 ÷ 已判定的有效回答；已判定＝正確＋部分正確＋錯誤）。"
              "部分正確不算正確；無法判斷、未判分與執行錯誤都不計入分母。"]
    if counts[None]:
        lines += ["", f"**尚有 {counts[None]} 筆未判分，正確率不完整。**"]
    header = " | ".join(f"第{n}次" for n in range(1, repeats + 1))
    lines += ["", "## 各題結果", "", "✓ 正確　△ 部分正確　✗ 錯誤　? 無法判斷　E 執行錯誤　— 未判分", "",
              f"| 題目 | 類別 | {header} | 正確／已判定 |", "|---|---|" + "---|" * repeats + "---|"]
    for case_id, case_rows in cases.items():
        by_rep = {row["repetition"]: row for row in case_rows}
        marks = ["" if n not in by_rep else "E" if by_rep[n]["failed"] else MARKS[by_rep[n]["grade"]]
                 for n in range(1, repeats + 1)]
        case_correct, case_total = judged(case_rows)
        lines.append(f"| {cell(case_id)} | {cell(case_rows[0].get('category') or '')} | "
                     + " | ".join(marks) + f" | {case_correct} / {case_total} |")
    categories = defaultdict(list)
    for row in rows:
        categories[row.get("category") or "（未分類）"].append(row)
    lines += ["", "## 依類別", "", "| 類別 | 正確／已判定 |", "|---|---|"]
    lines += [f"| {cell(name)} | {ratio(*judged(group))} |" for name, group in categories.items()]
    lines += ["", "## 資料變動", "",
              "回答前後的規劃資料（planning_state）是否改變。不應寫入的題目必須是 0；寫入題重複同一句時通常只有第一次改變。"
              "空白代表當次無法讀取，不計入。",
              "", "| 題目 | 有變動／已檢查 |", "|---|---|"]
    for case_id, case_rows in cases.items():
        checked = [row for row in case_rows if row.get("planner_changed") in ("True", "False")]
        changed = sum(row["planner_changed"] == "True" for row in checked)
        lines.append(f"| {cell(case_id)} | {changed} / {len(checked)} |")
    lines += ["", "## 耗時（秒）", "",
              "只計成功執行的回答；空白代表未知或不適用（例如沒有查詢或寫入），不當成 0。P90 以最近排名法計算。",
              "", "| 項目 | 筆數 | 中位數 | P90 |", "|---|---|---|---|"]
    for label, key in TIMINGS:
        values = [row[key] for row in valid if row[key] is not None]
        lines.append(f"| {label} | {len(values)} | {seconds(statistics.median(values) if values else None)} | "
                     f"{seconds(p90(values) if values else None)} |")
    called = [row for row in valid if row.get("model_called") == "True"]
    reported = [row for row in called if row["prompt_tokens"] is not None or row["completion_tokens"] is not None]
    lines += ["", "## Token 用量", "",
              "只加總服務實際回報的用量；未呼叫模型的回答（例如寒暄快速回覆）不列入，未回報者另計、不估算。", "",
              "| 項目 | 筆數 |", "|---|---|", f"| 呼叫模型的回答 | {len(called)} |",
              f"| 服務有回報用量 | {len(reported)} |", f"| 服務未回報用量 | {len(called) - len(reported)} |",
              "", "| 項目 | 合計 | 每筆中位數 |", "|---|---|---|"]
    for label, key in (("prompt tokens", "prompt_tokens"), ("completion tokens", "completion_tokens")):
        values = [row[key] for row in reported if row[key] is not None]
        lines.append(f"| {label} | {int(sum(values)) if values else '—'} | "
                     f"{f'{statistics.median(values):g}' if values else '—'} |")
    notes = [row for row in rows if (row.get("review_notes") or "").strip()]
    if notes:
        lines += ["", "## 判分備註", ""]
        lines += [f"- {cell(row['case_id'])} 第 {row['repetition']} 次（"
                  f"{'E' if row['failed'] else MARKS[row['grade']]}）：{cell(row['review_notes'].strip())}"
                  for row in notes]
    return "\n".join(lines) + "\n"


def main(argv=None):
    parser = argparse.ArgumentParser(description="Summarize a human-graded evaluation CSV as Markdown.")
    parser.add_argument("csv", type=Path)
    parser.add_argument("--output", type=Path, help="New Markdown file; an existing file is never overwritten")
    args = parser.parse_args(argv)
    try:
        text = report(load_rows(args.csv), args.csv.name)
        if args.output:
            with args.output.open("x", encoding="utf-8") as stream:
                stream.write(text)
            print(f"Saved: {args.output}")
        else:
            sys.stdout.write(text)
        return 0
    except FileExistsError:
        parser.exit(2, f"輸出已存在，請指定新的檔名：{args.output}\n")
    except (OSError, ValueError) as exc:
        parser.exit(2, f"讀取或輸出錯誤：{exc}\n")


if __name__ == "__main__":
    raise SystemExit(main())
