# Latency optimization (2026-12-19)

The reported greeting/reminder turn took 47.021 seconds and made five sequential model requests. Recorded stages: planning 11.4952 s, plan review 9.0092 s, plan revision 4.2758 s, answering 13.2651 s, answer review 8.8379 s. These are client-observed request durations, not server GPU timings. The saved request contained a preceding homework question and answer, so it was not an empty-history greeting.

The program had already rejected unsupported course facts before the plan reviewer repeated that same diagnosis. The new flow sends this specific, deterministic rejection directly to the existing one-shot revision. Revised plans still pass program checks, write guards are unchanged, and model answer review remains required. Other types of planning findings still retain review. No extra request, retry, input truncation, model change, or inference limit is introduced.

The previous session's conservative simple-lookup policy is included: matching read-only lookup templates may skip model reviews only after program checks pass; corrected evidence and program answer findings restore answer review.

Opening greetings now use the normal model flow too. They can produce natural replies and evidence-grounded reminders instead of a canned introduction. This does not guarantee reminders on every greeting.

Regression tests replay an unsupported-facts plan followed by a corrected query: the optimized path makes four model requests instead of five, retaining final answer review. This demonstrates removal of one request, not a measured 9-second speedup against the live service. Live end-to-end latency and answer quality must still be measured on the active model service.
