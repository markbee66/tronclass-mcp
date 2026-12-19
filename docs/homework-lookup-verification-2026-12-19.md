# Homework lookup routing fix and Cloudflare verification

## Change

Complete read-only questions such as `我要完成甚麼作業` no longer activate the write-command gate merely because they contain `我要` and `完成`. Whole-question patterns preserve write guards for compound commands and explicit completion updates. No model classifier or extra model request is added. Course evidence and normal independent review remain intact.

Answer evidence now includes the scenario's today/yesterday/tomorrow dates. Instructions distinguish overdue deadlines from today's deadlines and announcement-only reminders from assignments with submission records. These instructions do not guarantee model correctness.

## Automated validation

754 tests passed. All five evaluation datasets passed dry-run (3, 1, 20, 14, and 6 cases). The focused integration regression confirms no planning_state query, no write-tools/actions schema, one course_work retrieval, calendar evidence, and no saved updates. Tests use fake models; the following live checks are separate manual acceptance checks.

## Manual Cloudflare checks

All checks used Workers AI, the sample course database, and an isolated temporary planner database. No Ollama/VM endpoint was called. Credentials and account URLs are excluded from this report.

- Qwen default model, default thinking: approximately 235.83 seconds overall before a Cloudflare HTTP 408 during answer generation. Planning completed at 65.32 s, review at 99.08 s, revision at 115.45 s. Answer request failed after roughly 120 seconds. This is a service-side timeout, not a local timeout. An earlier manual harness attempt had an incorrectly assembled API route and returned HTTP 404; the route was corrected before the acceptance run. Application endpoint code was unchanged.
- GLM Flash, thinking off for this manual check only: 51.379 seconds, six model requests. Stage durations: planning 1.2546 s, plan review 9.7501 s, plan revision 3.8941 s, answering 17.6128 s, answer review 9.1405 s, answer revision 8.3050 s. review_policy no longer reports write_request. Tools were courses, assignments, personal_tasks, and course_work; no write context and no saved updates.

## Acceptance limits and remaining defects

Routing regression passed, but overall live answer correctness did NOT pass. GLM's final answer said four unfinished assignments while listing six, did not label the overdue item explicitly, and omitted other assignments lacking submission records. The reviewer also made contradictory claims about null course scope and incorrectly objected to a supported overdue conclusion. The query-routing patch is not a fix for those broader reviewer/answer-quality defects. A passing program recheck is not a human acceptance result.

The 51.379-second Cloudflare run cannot be used as a controlled speedup comparison with the earlier VM result: model, service, and thinking configuration differ. No permanent model/default configuration was changed.
