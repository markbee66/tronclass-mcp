# Homework facts and reviewer-contract repair

## Confirmed defects

The saved Cloudflare run showed a reviewer treating null scope as invalid while proposing null again, requiring a nonempty reply before tools ran, and proposing an unsupported focus_action=query. Reviewers now receive an explicit contract: null can mean all visible courses, calls can pair with an empty reply, focus actions are retain/replace/clear, course focus is valid for a specified course, and an all-course overview must clear old scope. No reviewer finding is silently discarded by free-text heuristics.

A new regression also reproduced a program-check bug in official notice A06. The assignment name was before a comma and the actual paper-submission deadline was in a continuation clause; the old parser omitted that date and kept the raw 23:59 field. The parser now retains continuation clauses until another numbered assignment begins. A06 supplies 13:40, while other assignments' dates remain out of scope.

## Deterministic homework facts

homework_facts.py summarizes only retrieved assignment records. It deduplicates records, distinguishes submitted/unsubmitted/unknown, and uses the existing effective-deadline source logic plus conservative year/time checks. Missing submission records are unknown, not unsubmitted. A submission is not proof that a learning task is complete. Missing years are not guessed from the computer clock; a matching original assignment date may provide the year. Date-only fields do not become midnight deadlines. Raw tool evidence is retained.

The known sample has 14 assignments: 6 explicitly submitted and 8 explicitly unsubmitted. These are fixture facts, not production claims. An explicit wrong global unsubmitted count can trigger the existing one-shot answer revision even if the model reviewer approves. If the count is still wrong, the answer is blocked and program counts are shown. Scope-sensitive, hypothetical, approximate and unknown-status cases are deliberately left unbound rather than guessed. This does not verify every paraphrase, list completeness or general answer claim.

## Limits

No model switch, token cap, input truncation, new classifier call or retry loop was added. Program facts add structured context; fewer revisions or lower latency have not been demonstrated with live models. Reviewer false positives can still occur; the repair supplies previously missing semantics and strengthens literal checks, not a proof of model correctness. Only offline tests and fake model services are used for this change.

## Lossless repeated-notice representation

course_work repeats each course's notices on multiple assignment rows. The answer/review context now contains announcement_refs and one announcement_index. Raw tool results and exported evidence are unchanged. A round-trip regression reconstructs the original structure exactly, and different versions with the same notice ID remain separate. This is reference deduplication, not truncation or omission. Reviewers are explicitly told how to read the references.
