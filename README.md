# PipelineMedic AI

A CI repair prototype for Quackathon. Inspect a failed build, propose a focused patch, review the diff and approve an isolated repair PR.

## Run locally

Requires Python 3.11+.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app:app --host 127.0.0.1 --port 8067
```

Open http://127.0.0.1:8067. Demo mode needs no API key. Choose a missing Python dependency, incorrect npm build command, or incorrect pytest entrypoint. The optional HTTP 503 and recovery trace is explicitly simulated.

## Live Produck setup

Set PRODUCK_API_KEY in the backend environment. Never commit credentials. Connect GitHub in Produck Connections. The MCP routes tab lists actual tool schemas and lets you discover routes using search. The default live investigation uses built-in GitHub and OSV adapters. Enter a failed run ID and requirements.txt; no route snippets are needed. At least one existing pinned Python dependency is required for the OSV query.

Search and execute accept async JavaScript functions. Template placeholders such as `{{repo}}`, `{{run_id}}`, `{{file_path}}` and `{{logs}}` are JSON-escaped by the backend; do not quote them again. Read snippets must return a string or an object containing `logs` or `content`. Publication snippets must create an isolated branch, update the proposed file and open a PR; the explicit approval checkbox is required. The console runs trusted operator-authored snippets, not untrusted code.

## Verified status

Real Produck initialization, search, GitHub authenticated account verification and OSV dependency lookup succeeded during development. Public GitHub metadata also succeeded before connection, but a later request returned 403. GitHub repository listing succeeded after authorization. Repository contents and Actions routes still return HTTP 401 through Produck, so the full repair PR and green CI sequence is not verified. A connected GitHub browser session alone does not resolve this route authorization issue.

The diagnosis engine is deterministic and rule-based. Static/idempotence checks do not establish that CI passes. The known-package allowlist is not a malware scan; OSV checks known advisories for a specific package/version. New package versions and provenance require review. There is no auto-merge or production deployment.

## Tests and evidence

```powershell
python -m unittest discover -s tests -v
```

The main CI workflow runs application tests and Python compilation. Run `python live_check.py` with your own Produck key to save fresh sanitized receipts locally. Local account inventories and machine-specific receipts are excluded from this repository.

`examples/demo-repo` contains an intentionally failing fixture with httpx missing from requirements. Copy it into a separate demo repository to demonstrate failure, repair PR and passing CI. Its nested workflow is a template and is not active in this application repository.

## Limitations

Localhost console only: production authentication and hosting hardening are not implemented. Run history is in memory. Route bindings are stored in browser local storage; do not include credentials in them. Live repair routes require integration verification. No submission video has been produced.

## Hackathon alignment

PipelineMedic targets the kickoff deck's useful end-to-end product, multi-service Produck search/execute, and reliability criteria. The no-key demo is a simulation; live receipts and a verified repair PR are still needed for the complete submission.

## Built-in repair adapter

The adapter discovers routes, reads the failed job and source file at the run commit, checks existing pinned dependencies with OSV, proposes a patch and publishes an isolated branch and PR after approval. Publication checks the source SHA for concurrent changes. Writes are not automatically retried. Redirect-only log routes stop with an explicit error because this router does not return usable log text. The managed GitHub route authorization problem still prevents remote end-to-end verification.

## Produck dashboard in the app

The MCP routes page now includes Dashboard, API keys, Connections and Usage links plus **Check live Produck integration**. This performs real search and execute requests for GitHub Actions, repository file access and an OSV query. Each provider result is displayed separately. Passing read checks does not claim a successful repair. The API key stays in the backend environment; dashboard login cookies are never copied into PipelineMedic.

The dashboard manages your Produck account; the application calls the hosted endpoint https://agentic.tryproduck.com/mcp. A dashboard link alone is not an API integration.
