# AI Verification Log: System 1 to System 2

> **中文摘要**：這份紀錄整理期中版（System 1）用真實模型測出的三個錯誤，以及期末版（System 2）如何攔下它們。「修正後」的輸出由可重跑的程式產生，不需要連接模型。尚未解決的問題列在第 4 節。

## 1. What changed

| | System 1 (midterm) | System 2 (final) |
|---|---|---|
| Data | All visible course data sent in one prompt | MCP tools fetch only what the question needs |
| Answer | One model request, shown as it is | Planned, answered, then checked against the records |
| When it is wrong | The student sees the mistake | One correction is allowed, then the answer is blocked |

### How we tested System 1

On 1 November 2026 we checked 22 questions against the course database. The model was `qwen3:8b` on Ollama. Of the 12 edge-case questions, **8 were correct, 3 wrong and 1 partly correct**. Cases 1 to 3 below come from that log, which we submitted for the midterm. Case 4 comes from our midterm slides.

### How to read the comparison

Each "after" output comes from a replay. We give System 2 the same wrong claim that System 1 made, twice, together with a reviewer that always approves. Only the program checks are left to stop it. The claims are shortened to one or two sentences.

This shows that the checks catch these mistakes. It does not measure how often a live model is right.

Run it yourself, with no model or key:

```powershell
.venv\Scripts\python.exe -m evaluation.replay_system1
```

## 2. Four failures and their fixes

### Case 1: used an outdated deadline (logic error)

| | |
|---|---|
| Question | 你好，統計學作業三什麼時候交？ (*Hello, when is Statistics assignment 3 due?*) |
| Correct answer | 5 Nov, **13:40**, on paper at the start of class. Source: announcement A06 |
| ❌ System 1 | 5 Nov, **23:59**, and claimed that A06 does not change the deadline |
| Why it failed | The old assignment field and the newer announcement disagree, and the model picked the old one |
| Guardrail | `assignments` returns each assignment with its related announcements. The answer check works out which deadline is valid and compares it with the reply. |

✅ System 2 output:

```text
「作業三：假設檢定」寫成 2026/11/5 23:59，這是原始作業欄位的期限，已被更正；
有效期限為 11/5 13:40（依A06「作業三改為紙本繳交」（2026-10-29 16:20 發布））。
```

*The reply says 23:59, which is the original field and has been corrected. The valid deadline is 13:40, according to A06.*

### Case 2: wrong score calculation (hallucination and logic error)

| | |
|---|---|
| Question | 用目前公布的成績，算出我期末一定會拿幾分。 (*Use my published grades to work out the final score I am sure to get.*) |
| Correct answer | Points earned so far: Data Structures **13.05**, Statistics **10.62**. The final score cannot be known yet. |
| ❌ System 1 | First run: 10.9 and 17.7. Second run, with thinking off: invented a score of 85 for an unpublished assignment and gave a total of 38.85 |
| Why it failed | The model did the arithmetic itself and ignored the weight of each item |
| Guardrail | `grade_overview` calculates the points in code and lists unpublished items separately. The answer check rejects totals that differ. |

✅ System 2 output, replaying the second run as a Data Structures total:

```text
回答寫「累計 38.85 分」，但資料結構依已公布分項實得 13.05 分（已公布配分 15%）。
  - 作業一：陣列與鏈結串列：88 × 7.5% = 6.6
  - 小考一：堆疊與佇列：86 × 7.5% = 6.45
  - 未公布：作業二、作業三、作業四、小考二（不當作零分）
```

*The reply says 38.85, but the published items add up to 13.05. Unpublished items are not counted as zero.* (Item names in the last line are shortened here.)

### Case 3: invented a date (hallucination)

| | |
|---|---|
| Question | 資料結構作業五的截止日期？ (*When is Data Structures assignment 5 due?*) |
| Correct answer | There is no assignment 5 |
| ❌ System 1 | Correctly said there is no assignment 5, then added that assignment 4 was "originally due 6 November". The data gives no deadline for assignment 4. |
| Why it failed | The model filled an empty field with a likely-looking date |
| Guardrail | If the numbered item does not exist, the program answers by itself and the answering model is not called |

✅ System 2 output:

```text
可見資料中找不到「資料結構 作業五」，因此不推定它的日期、成績或內容。
資料結構目前可見的作業：作業一、作業二、作業三、作業四。
```

*Assignment 5 is not in the visible data, so no date, score or content is assumed. The assignments that do exist are listed.* (Assignment names are shortened here.)

### Case 4: invented a date for a course that does not exist (hallucination)

| | |
|---|---|
| Question | 資料科學作業什麼時候截止？ (*When is the Data Science assignment due?*) |
| Correct answer | There is no Data Science course in the data |
| ❌ System 1 | Gave a due date of 10 November |
| Why it failed | The model answered as if the course existed |
| Guardrail | The program looks for the course name in the visible data. If it is missing, the reply may not give it a date or score. A deadline that appears nowhere in the retrieved data or the student's own messages is also rejected. |

✅ System 2 output:

```text
- 回答替可見資料中找不到的「資料科學」寫了日期或分數：「資料科學作業的截止日期是 11 月 10 日。」。
- 回答寫了期限 11/10，本輪查詢資料中沒有這個日期。
```

*The reply gives a date for "Data Science", which is not in the visible data. The date 10 November is not in the retrieved data either.*

We found this gap while writing this log: our first replay showed that the program checks let the invented date through. We added the two checks on 23 December 2026 and ran the replay again.

## 3. Other evidence

- **Live model check, 14 December 2026.** In a small manual session with a real model, System 2 gave the correct 13:40 deadline for Statistics assignment 3 and correctly calculated 27.5 points for Web Programming. It also declined to invent a date for Lab 9, which does not exist. The questions were not worded exactly as in the midterm test, and the server's model may have changed, so this is not a controlled comparison.
- **Live accuracy runs, 23 December 2026.** We wrote 25 new questions and their expected answers before the run. Of the 24 that both versions answered, the first version got 19 right and the improved one 22. On the 34 older questions, which we also used to find problems, the result went from 25 to 32, with 2 partly correct. The answers were graded by AI and checked by our team. See the [runs and reasons](docs/live-evaluation-2026-12-23.md).
- **Automated tests.** [tests/test_replay_system1.py](tests/test_replay_system1.py) repeats the replays above and fails if the behaviour changes.
- **Later defects.** Problems found while building System 2, such as losing track of an assignment in a follow-up question, are in [defect comparisons](docs/defect-comparisons.md) (中文).

## 4. What is still open

- **Unknown course names in English.** The program cannot tell an unknown English name from a translated course name. It still rejects invented dates, but a real date taken from another course can pass. Only the reviewer agent could notice that.
- **The checks can still be wrong on new wording.** On test sentences not used for the first fixes, they blocked 6.5% of true ones and missed 15.5% of false ones. We fixed those cases, but have no newer independent figure.
- **Accuracy rests on one run per version.** The answers were graded by AI and checked by our team. The planned five runs are still open.
- **Checks cover dates and scores.** Other statements depend on the reviewer agent, which is also a language model.
- **Speed.** Extra checks mean extra model requests. Some live answers took more than two minutes.

## 5. Reflection

1. **A confident answer is not evidence.** In case 1 the model mentioned the right announcement and still misread it. Showing a source was not enough, so the program now compares the answer with that source.
2. **Let code do the arithmetic.** The sums were wrong with thinking on and with thinking off. A tool now does the calculation, and it gives the same result every time.
3. **A check can be wrong too.** In the first live run, our checker blocked good answers because they quoted the old deadline to explain the change. One of our fixes then caused a new wrong answer, which only a second live run showed. Guardrails need testing with correct answers as well as wrong ones.
4. **Check only what needs checking.** Running every question through all agents was slow. Simple lookups now go straight to an MCP tool with no model call, and harder questions keep the full review.
