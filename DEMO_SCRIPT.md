# Demo recording outline (under 3 minutes)

0:00–0:20 — Explain the problem and show the repository and successful application CI.
0:20–1:00 — Show the explicitly simulated missing dependency case, evidence, diff, and error/recovery trace.
1:00–1:30 — Run the live check under Integrations and show the separate statuses, real Produck search and OSV receipts.
1:30-2:15 - Inspect recorded failed run 52857215150, PR #4 and passing post-merge run 53067268981. Show the real diff and CI links. A new live investigation can be shown separately; do not open a duplicate PR just for the recording. If a live call fails, show the actual error.
2:15–2:45 — Show approval, source-change protection and no-merge policy, then describe the remaining limitation.

This is a script, not a recorded video. Record the real app and actual results.

## Review and history additions

Show **Supporting log lines & safety checks** after the diagnosis: the exact matching log line, one-file scope, OSV result when actually retrieved, and CI state. Open **Run history** to show local persistence and live/simulation filters. The PR and run links are recorded reference evidence; do not present opening those links as a new live repair. New publication always requires a fresh review.
