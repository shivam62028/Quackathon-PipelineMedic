# PipelineMedic AI — Quackathon submission draft

PipelineMedic helps developers investigate CI failures and prepare focused, reviewable repairs. Its local dashboard includes three no-key simulated cases and a built-in GitHub + OSV workflow through Produck MCP search and execute. Human approval is required before opening a repair PR; no merge or deployment is automatic.

Verified: public source repository, successful application CI, real Produck discovery and execution, GitHub account verification/repository listing and OSV lookup.

Blocked: Produck managed GitHub Actions/contents/write routes return HTTP 401 despite the connected GitHub account. No failed-run-to-repair-PR-to-green-run sequence has been completed. Do not claim one in the submission until verified.

Implementation uses deterministic repair rules. An allowlist is not a malware scan. Existing pinned dependencies can be checked against known OSV advisories, which does not establish package safety.
