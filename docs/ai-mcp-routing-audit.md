# AI and MCP routing audit

## Decision

AI and MCP solve different problems. A model interprets language and drafts explanations; MCP standardizes access to tools/resources. Neither is required for every local operation. This audit follows the current source, not the number of UI features.

| Work | Current implementation | Decision |
| --- | --- | --- |
| Browse course data | app.py render_data, CourseRepository | Already plain program/database access; no AI needed. |
| Exact course list, classroom, instructor chat questions | direct_query.py, optional direct_course_queries | New default web path reads the existing student-scoped read-only repository and renders fields directly. Zero model and MCP calls on that answer path. Possible room/instructor change notices, ambiguous names, compound requests and unsupported questions fall back. |
| Date comparisons and relative dates | assistant.py calendar_reference and program checks | Program supplies reference dates. Announcements can override raw fields, so a general deadline question is not reduced to raw SQL date lookup. |
| Available-time arithmetic, dependency-aware task sorting | planning.py build_plan; planner_ui.py task_plan form | Already deterministic. Form execution does not need an LLM. Keep MCP as the shared tool interface used by UI and chat; removing it is not the main latency opportunity. |
| Workload/capacity checks | workload.py workload_analysis, workload_overview form | Already deterministic and rendered without an answer-model rewrite. Chat may still use an LLM to interpret the request. |
| Weighted-grade arithmetic | evidence.py grade_calculation, mcp_server.py grade_overview | Program arithmetic; model can explain results, but must not recompute or invent unpublished scores. |
| Task/progress/profile edits from forms | planner_ui.py and MCP write tools | No natural-language interpretation needed. Keep centralized authorization, validation, revision checks and atomic writes rather than duplicating write logic in UI. |
| Natural-language edits | learning_actions.py, write_request.py | Model proposes structured intent; program verifies target and explicit values before writing. No automatic writes from inferred intent. |
| Conflicting notices, cross-course explanation, open-ended learning questions | assistant.py and review flow | Keep evidence retrieval and model reasoning; quality/reviewer issues documented separately remain unresolved. |
| Thinking advice | thinking_policy.py | New deterministic heuristic, no classifier-model request or MCP call. Web requests automatically apply the recommendation for the two declared model profiles unless manual override is selected. The fixed remote model uses its developer-configured Qwen3.8 27B profile without user selection; unknown local aliases still need a family declaration. |

## What the new direct path does not bypass

The direct path uses the same CourseRepository enrollment filtering, parameterized queries and read-only SQLite connections. Explicit pending assignment lists use one snapshot of courses, assignments, submissions and announcements. The shared homework facts code checks deadline overrides against the reference time. Unresolved dates and unknown submissions remain separate. This list does not infer personal progress or generate a schedule.

Grades, individual deadline questions, writes, greetings and context-dependent questions keep their existing flows. Direct answers record model_called=false, mcp_called=false, zero model requests, null token usage and local repository sources. They do not claim independent review.

The Streamlit page may still use local MCP for other widgets during its normal startup/reruns. The zero-MCP claim is scoped to the direct answer path, not the entire application process.

## Performance evidence and limits

Offline regression tests use a forbidden model and forbidden MCP host to prove exact lookups make no such calls. This establishes eliminated requests, not live latency savings. No real service or VM was contacted for this change. Course metadata and write guards are retained; no input truncation, token cap, smaller default model or automatic retry was introduced.

The earlier Cloudflare/VM timings were different models and settings and are not controlled comparisons. Broad answer-quality defects, including count inconsistencies and reviewer false positives, are not declared fixed by these changes.
