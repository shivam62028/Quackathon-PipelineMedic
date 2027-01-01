# PipelineMedic AI — Quackathon submission draft

PipelineMedic helps developers investigate CI failures and prepare focused, reviewable repairs. Its local dashboard includes a no-key catalog of simulated source/configuration cases and a built-in GitHub + OSV workflow through Produck MCP search and execute. Human approval is required before opening a repair PR; no merge or deployment is automatic.

Verified with real services: [failed Demo CI run #1](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52857215150) led to a one-line [repair PR #4](https://github.com/shivam62028/Quackathon-PipelineMedic/pull/4) adding `httpx==0.29.0` to `requirements.txt`. Two checks passed on the PR. A person merged it into `demo/failing-dependency`, and the [post-merge run passed](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/53067268981). The application branch `main` was not changed by that merge. Earlier PRs #1 and #3 are historical duplicates of this dependency repair.

Produck use: hosted search for route discovery; hosted execute for OSV, commit details and the repair scope check; Produck app tools for Actions, file contents and writes, because the hosted router marks those GitHub routes connect_required and returns HTTP 401. The dashboard reports each layer separately, refuses cut responses, and never repeats a write whose outcome is unknown.

Implementation uses deterministic repair rules. An allowlist is not a malware scan. Existing pinned dependencies can be checked against known OSV advisories, which does not establish package safety.


Reviewer experience: no-key simulations, matching log citations, a proposed-file scope summary and separate static/CI verification. Investigations persist locally across restarts; interrupted publication never automatically retries a write. The History page links to the previously recorded failed build, repair PR and repaired CI. See [JUDGE_GUIDE.md](JUDGE_GUIDE.md) for a reproducible walkthrough.

Submission video: still to be recorded. [DEMO_SCRIPT.md](DEMO_SCRIPT.md) provides the under-three-minute outline.


Optional sandbox validation compares selected Python unittest snapshots before publication in resource-limited, network-disabled Docker containers. It requires a trusted local Docker engine and offline wheels. Missing setup never counts as a pass; strict mode can require validation. Container execution is separate from full CI and is not VM isolation. Local policy/API tests pass, and the [published sandbox-runtime job](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/53062404594) passed real container smoke tests. This restricted agent process cannot access the local Docker engine pipe, and a live before/after comparison of the example repository remains unverified. See SANDBOX.md.


Expanded inspection covers Python, JavaScript/TypeScript, JSON/JSONC, TOML, INI, YAML, Dockerfiles, Makefiles, shell scripts and other bounded text source. Automatic proposals remain format-specific and evidence-triggered; general runtime/logic repairs need a developer. New format coverage is fixture-tested, while the previously recorded live evidence covers the requirements.txt repair only.
