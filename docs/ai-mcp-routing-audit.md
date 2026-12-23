# AI and MCP routing audit

## Decision

AI and MCP solve different problems. A model interprets language and drafts explanations; MCP standardizes access to tools/resources. Neither is required for every local operation. This audit follows the current source, not the number of UI features.

| Work | Current implementation | Decision |
| --- | --- | --- |
| Browse course data | app.py render_data, CourseRepository | Already plain program/database access; no AI needed. |
| Exact course list, classroom, instructor chat questions | direct_query.py, optional direct_course_queries | The default web path uses student-scoped read-only MCP tools and renders fields without model calls. Possible room/instructor change notices, ambiguous names, compound requests and unsupported questions fall back. |
| When one assignment is due | assignment_deadline.py | Code answers questions in Chinese from the course_work tool. It follows the latest notice that gives a single date, quotes it and lists the replaced times. A notice that may change the date without settling it, an unknown assignment, a question in English, or anything else in the question falls back to the model workflow. |
| Date comparisons and relative dates | assistant.py calendar_reference and program checks | Program supplies reference dates. Announcements can override raw fields, so a deadline is never read from the raw field alone. |
| Available-time arithmetic, dependency-aware task sorting | planning.py build_plan; planner_ui.py task_plan form | Already deterministic. Form execution does not need an LLM. Keep MCP as the shared tool interface used by UI and chat; removing it is not the main latency opportunity. |
| Workload/capacity checks | workload.py workload_analysis, workload_overview form | Already deterministic and rendered without an answer-model rewrite. Chat may still use an LLM to interpret the request. |
| Weighted-grade arithmetic | evidence.py grade_calculation, mcp_server.py grade_overview | Program arithmetic; model can explain results, but must not recompute or invent unpublished scores. |
| Task/progress/profile edits from forms | planner_ui.py and MCP write tools | No natural-language interpretation needed. Keep centralized authorization, validation, revision checks and atomic writes rather than duplicating write logic in UI. |
| Natural-language edits | learning_actions.py, write_request.py | Model proposes structured intent; program verifies target and explicit values before writing. No automatic writes from inferred intent. |
| Conflicting notices, cross-course explanation, open-ended learning questions | assistant.py and review flow | Keep evidence retrieval and model reasoning; quality/reviewer issues documented separately remain unresolved. |
| Thinking advice | thinking_policy.py | New deterministic heuristic, no classifier-model request or MCP call. Web requests automatically apply the recommendation for the two declared model profiles unless manual override is selected. The fixed remote model uses its developer-configured Qwen3.8 27B profile without user selection; unknown local aliases still need a family declaration. |

## What the new direct path does not bypass

The chat lookup path uses the session MCP gateway with the context and read-only retriever roles. The server binds the student and reads assignments, submissions and notices in one course_work snapshot. Shared homework checks separate unknown submissions and uncertain deadlines. Duplicate assignments or inconsistent course scope stop the lookup. A failed MCP call never falls back to direct database access.

For today's work, task_plan computes a separate suggestion from registered tasks, progress, goals and available time. Unregistered assignments are not scheduled automatically. A request for the pending list alone does not generate a plan. More complex prioritization, edits and contextual questions retain the model workflow.

The answer records model_called=false, mcp_called=true, zero model requests, null token usage, tool results and their provenance. No independent AI review is claimed. The pre-existing data browser in the web app still reads a local snapshot separately.

## Local semantic routing

The web app tries exact rules first. Eligible short questions are compared with Chinese examples using normalized CLS vectors from a pinned quantized BGE-small-zh-v1.5 ONNX model. A candidate must match an independent scope check, reach cosine similarity 0.78 and lead the next intent by 0.045. These are heuristic thresholds, not calibrated probabilities. Missing weights or uncertain matches fall back to the regular workflow. Only the local encoder and example vectors are cached. Tool data is read afresh through MCP. The local_routing metadata records the selected intent and, for embedding matches, the encoder revision, similarity and margin. model_calls counts generative requests.

| Sample question | Tool after courses | Median backend time |
| --- | --- | ---: |
| 我還欠哪些功課 | course_work | 18.9 ms |
| 我這學期修了幾門課 | no additional tool | 9.8 ms |
| 今天有什麼要忙的 | task_plan | 14.5 ms |
| 今天還有多少空檔 | availability | 13.6 ms |
| 這禮拜的工作量能消化完嗎 | workload_overview | 14.2 ms |

Each question ran once before ten measured repetitions on a shared local stdio MCP host with sample data and isolated planner storage. The first question took 1.521 s including startup. All five used local embeddings with zero generative calls. These examples measure backend time only and do not establish accuracy on unseen questions. Run tests/test_semantic_routes.py after installing the assets to exercise the actual encoder.

## Cross-provider routing check

Using both Cloudflare Workers configurations (Qwen3.8 27B and GLM4.7 Flash), run each prompt below with no history, isolated planner storage and real local stdio MCP. Intercept generation at the client boundary. The two configurations made identical routing decisions in all 25 cases. This checks routing only. It does not measure remote model quality or generalization to arbitrary wording.

| Expected path | Prompts |
| --- | --- |
| Local homework and daily planning | 早安我需要完成甚麼、早安我今天要完成甚麼作業、我今天要完成的作業 |
| Local availability | 今天什麼時候有空、我今天可以讀多久 |
| Local workload | 這星期忙得完嗎、這週時間夠用嗎、我這週工作量大嗎 |
| Other local reads and planning | 我選了哪些科目、今天要處理哪些事情、我今天有什麼作業到期、還有哪些功課沒做完、資料結構是誰教的呀、資料結構在哪間教室、我這學期上了哪些課 |
| Regular flow, generation intercepted | 我今天有什麼、我今天排了什麼、幫我更新待辦、我今天有幾堂課、哪些課程有作業、我已經修了哪些課、明天有哪些作業沒交、我今天還有幾小時能做統計、早安、我今天要完成什麼作業並保存 |

An unscoped opening question now explicitly states the default date assumption. Its response separates today's tentative schedule from unsubmitted assignments across all dates. With prior turns, the same unscoped follow-up retains the regular context-aware flow.

## Earlier exact lookup measurements

A prior chat log for 我今天要完成什麼作業 recorded 72.236 s including four model calls (72.1046 s). This is a historical example, not a controlled comparison. The following backend measurements used the sample course database, isolated planner storage, a real local stdio MCP server and a client that raises on any model request. The first call included MCP startup (1.538 s). Each subsequent row reports 20 warm measurements excluding browser rendering.

| Question | MCP tools | Median | Maximum | Model calls |
| --- | --- | ---: | ---: | ---: |
| 我今天要完成什麼作業 | courses, course_work, task_plan | 29.7 ms | 32.8 ms | 0 |
| 我還有什麼課程 | courses | 11.7 ms | 14.6 ms | 0 |
| 我還有哪些作業沒交？ | courses, course_work | 23.7 ms | 26.6 ms | 0 |
| 今天有哪些作業到期？ | courses, course_work | 22.7 ms | 25.5 ms | 0 |

For presentation evidence, retain the actual before and after logs with route, tool names, model call count, reference time and elapsed time. Compare output correctness as well as latency. No remote model was contacted for this measurement.

### Calendar scope and time limits

The local reader extracts dates and a single time budget before intent matching. Relative dates use the scenario clock. The embedding model sees a normalized day or week label. Only the extracted dates and numeric budget supply tool arguments. Weekly availability clips registered intervals to the requested range. Workload remains cumulative through the end date. Daily plans use saved tasks and never persist predictions. Unsupported combinations return to the regular workflow. See tests/test_local_calendar.py for date rollover, deadline filtering and read-only boundaries.
