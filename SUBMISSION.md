# PipelineMedic AI — Quackathon submission draft

PipelineMedic helps developers investigate CI failures and prepare focused, reviewable repairs. Its local dashboard includes three no-key simulated cases and a built-in GitHub + OSV workflow through Produck MCP search and execute. Human approval is required before opening a repair PR; no merge or deployment is automatic.

Verified with real services: a [deliberately failed run](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52857215150) led to a one-line [repair PR](https://github.com/shivam62028/Quackathon-PipelineMedic/pull/1) whose [CI passed](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52857400739). The current version repeated this from the same failed run with [PR #3](https://github.com/shivam62028/Quackathon-PipelineMedic/pull/3), whose [CI also passed](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52863579839). Both PRs are left for a person to merge.

Produck use: hosted search for route discovery; hosted execute for OSV, commit details and the repair scope check; Produck app tools for Actions, file contents and writes, because the hosted router marks those GitHub routes connect_required and returns HTTP 401. The dashboard reports each layer separately, refuses cut responses, and never repeats a write whose outcome is unknown.

Implementation uses deterministic repair rules. An allowlist is not a malware scan. Existing pinned dependencies can be checked against known OSV advisories, which does not establish package safety.
