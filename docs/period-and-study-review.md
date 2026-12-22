# Calendar routing and study evidence

## Why similar bugs kept appearing

| Change | What it solved | What remained |
| --- | --- | --- |
| 96d6518, 97451bb | Direct answers backed by read-only MCP calls | Adding more question templates could not resolve calendar ambiguity. |
| 87a203b, 6e0f4bd, e04ca75 | Local semantic matching, greeting handling and safer follow-ups | An intent match alone does not preserve dates or task scope. |
| 64a8a4e, e5b9512 | Calendar extraction, scoped reuse and compact course evidence | Individual days and calendar weeks still had different coverage. |
| 40d4c83, cf25f1e | Per-stage effort and non-thinking mode | A request that falls through to a model still pays for planning and review. |
| 168a0cc | Weekly assignment and report filters | The same completion intent with a rolling duration could fall through to generation. |

## Which layer owns each decision

1. `read_request.py` resolves an inclusive window using the scenario date. A rolling N days includes today as day one. Half a month means 15 days. Calendar months and Monday–Sunday weeks use their real boundaries. Numeric date ranges require ordered endpoints. A recurring rule, mixed date constraint or write should never silently lose a condition.
2. `direct_query.py` binds the requested action and title category. Completion lists use the same read-only MCP tools across windows. Date ranges are not instructions to create a plan. Keep completed tasks out, show waiting tasks explicitly, and keep submission status separate from personal work. Unsupported requests continue through the normal agent path.
3. `homework_facts.py` resolves the effective notice first. A month and day without a year can use the course's own dates when there is exactly one matching year. Missing evidence stays uncertain. No wall-clock year is inserted.
4. `study_evidence.py` considers published quizzes in the retrieved evidence. A cross-course suggestion requires a unique lowest record. It is an exercise suggestion, never proof of mastery or a substitute exam grade. A tie, an explicit restriction to exam data, a scoped query or conflicting snapshots suppress this fallback.
5. The program checker and answer reviewer see the combined candidate. Review can request a correction. A disputed suggestion is not forcibly appended after review. Duplicate grade fields are references only when the raw fields match. The program checker still receives the original data. Grade and announcement checks cover specific factual claims and do not guarantee semantic correctness.

## Evidence and limitations

| Observation | What it establishes |
| --- | --- |
| Earlier rolling-window turn took 58.764 s and 5 model calls. One local MCP replay took 1.888 s and 0 model calls. | The replay included four unsubmitted assignments, five personal items including a waiting task, and an unresolved deadline warning. Backend timing excludes UI and is not a benchmark. |
| Repacking the previous duplicate grade results reduced serialized tool records from 11,240 to 9,111 characters. | This measures payload size only. Token counts and response times depend on the model. |
| A remote Ollama run took 95.970 s and made a false claim about announcements it had not retrieved. After adding a check and revising guidance, a second run took 97.677 s with 13,138 input and 3,718 output tokens. | Both used sample grades, an isolated planner and no previous messages. The second response separated missing exam grades from a quiz-based practice suggestion. The original 119.195 s conversation had different context. These runs do not establish a speedup. |
| The second run repeated the recommendation. | A subsequent offline regression checks that a complete suggestion is displayed once. The final deduplication change was not timed remotely. |

## Regression practice

When adding an expression, change one factor at a time across the same questions. Vary the period, reference date, task state, evidence quality and model configuration. Include a negative case for dropped conditions, a conflicting record and an incorrect answer approved by a simulated reviewer. Assert the tool calls and retained checks as well as visible text. See `tests/test_period_and_study.py`, `tests/test_local_calendar.py` and `tests/test_evidence_compaction.py`.

## Shared read decision and stage effort

The same weekly request could previously fall through twice. Unrecognized wording prevented the direct route from running, then the write gate interpreted a description of work to complete as an instruction to record progress. Both 168a0cc and e3328e5 exhibited this behavior.

The assistant now parses the scenario date and request once. A complete `WorkLookup` keeps the category and whether personal tasks belong in the result. The direct route, write-context gate and action validator share this decision. The local encoder can distinguish completion from submission within a bounded question. Unknown words, mixed operations, unsupported constraints or weak matches cannot grant write permission. When a direct answer cannot be established, ordinary planning and explicit write checks still apply.

In a local replay, a weekly report request took 2.327 s and used three read-only tools with no generation. The earlier 40.936 s turn made four model requests. These observations measure individual backend runs.

For an automatically selected low-effort response with a program-computed study suggestion, only the initial drafting request uses non-thinking mode. The planner, independent reviews and revision retain their previous effort. A mocked Cloudflare Workers AI replay verified low, low, off and low. It does not measure live latency. See `tests/test_read_contract.py` for coverage.
