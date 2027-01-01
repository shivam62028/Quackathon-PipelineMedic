# PipelineMedic AI

A CI repair prototype for Quackathon. Inspect a failed build, propose a focused patch, review the diff and approve an isolated repair PR.

## Run locally

Requires Python 3.11+.

```powershell
python -m venv .venv
.venv\Scripts\python -m pip install -r requirements.txt
.venv\Scripts\python -m uvicorn app:app --host 127.0.0.1 --port 8067
```

Open http://127.0.0.1:8067. Select **Sample build** and click **Analyze failure** to try the demo without an API key. Its eleven scenarios cover Python manifests/source, workflow commands, JSON, Dockerfiles, Makefiles, shell scripts and an inspection-only TypeScript failure. The optional HTTP 503 and recovery trace is explicitly simulated.

## Live Produck setup

1. Set PRODUCK_API_KEY in the backend environment. Never commit credentials.
2. Connect GitHub in [Produck Connections](https://agentic.tryproduck.com/dashboard/connections).
3. Install the Produck plugin and link this computer. The backend finds the `produck` command on PATH or in `~/.produck/bin`. Produck's local service must be running: `Start-PipelineMedic.cmd` starts it in a minimized window if needed, or run `produck daemon` in a separate terminal and leave that open.
4. Choose **My repository**, then enter a repository, a failed run ID and a supported relative source/config path. No route code is needed.
5. Review the diff, approve it, then use **Check the repaired build** after the PR opens.

**Check live Produck integration** under Integrations runs real read checks and shows which transport serves each one. `python live_check.py [owner/repo]` does the same from a terminal.

After editing code, restart the server and run `python readiness_check.py`. This read-only check compares the running backend's startup fingerprint with the files on disk, verifies the multi-format catalog and checks Docker availability. An older server cannot silently appear current. Add `--live` for real Produck read checks, which use credits. Setup checks do not prove a repair PR or passing CI; those require the separate end-to-end workflow below.

Each layer has its own status: backend, Produck authentication, route discovery, GitHub route authorization, provider execution, complete evidence, repair publication and repair CI. A working layer never marks the next one as working. Listing the MCP tools proves only that the key was accepted.

## Verified status

The full chain ran against real services on 2026-12-31 (IST). These are external results, not mocks:

| Step | Evidence |
| --- | --- |
| Deliberately failed run | [Demo CI run 52857215150](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52857215150) on `demo/failing-dependency` |
| Repair PR, one line in `requirements.txt` | [PR #1](https://github.com/shivam62028/Quackathon-PipelineMedic/pull/1), left open for a person to merge |
| Passing repaired run (pull request) | [Demo CI run 52857400739](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52857400739) |
| Passing repaired run (push) | [Demo CI run 52857393059](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52857393059) |
| OSV lookup | httpx 0.29.0 and idna 3.22: no known advisories. Control query, requests 2.19.0: 10 advisories |

Creating the repair branch also triggered [run 52857381725](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52857381725), which failed as expected: at that moment the branch still pointed at the broken commit.

After the later changes to transport lookup, truncation and write handling, the full chain ran again from the same failed run:

| Step | Evidence |
| --- | --- |
| Repair PR, the same one-line change | [PR #3](https://github.com/shivam62028/Quackathon-PipelineMedic/pull/3), left open. The app confirmed that it holds exactly the approved patch |
| Passing repaired run (pull request) | [Demo CI run 52863579839](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52863579839) |
| Passing repaired run (push) | [Demo CI run 52863573358](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52863573358) |

On 2027-01-01, a fresh run of the same failure produced [PR #4](https://github.com/shivam62028/Quackathon-PipelineMedic/pull/4), adding only `httpx==0.29.0` to `requirements.txt`. Both checks passed on the repair commit ([push](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/53066836168) and [pull request](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/53066842848)). The owner merged PR #4 into `demo/failing-dependency`; [post-merge Demo CI run 53067268981 passed](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/53067268981). This merge did not touch `main`. You can inspect the original failed run again. The demo branch already contains the fix, so publication from that stale run should stop. Use a fresh failure to publish another repair.

As before, creating the branch triggered a run on the still-broken commit, which failed as expected: [run 52863562796](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52863562796).

No write response was lost in these runs, so recovery from a lost response is covered only by mocked tests and by read-only checks of its lookups against PR #1.

Only the missing-dependency repair has been verified live. The npm and pytest repairs are covered by local demo and unit tests.

The diagnosis engine is deterministic and rule-based. Static and idempotence checks do not establish that CI passes; only the CI run does. The known-package allowlist is not a malware scan. OSV reports known advisories for one exact version and says nothing about unknown or malicious code. There is no auto-merge or deployment.

## Tests and evidence

```powershell
python -m unittest discover -s tests -v
```

There are three kinds of evidence, and they are kept apart:

- **Simulated:** demo mode uses fixtures and labels them. It shows no live statuses.
- **Mocked:** the unit tests script every Produck and GitHub response. They never contact either service.
- **Real:** the links under Verified status, and the output of `live_check.py`.

A live run never falls back to fixtures; it stops with an error. The main CI workflow runs them and compiles the Python files. Run `python live_check.py` with your own Produck key for a real read-only check, saved locally. Local account inventories and machine-specific receipts are excluded from this repository.

`examples/demo-repo` is the intentionally failing fixture. Its live copy is the `demo/failing-dependency` branch, which holds only the fixture, so the application CI on `main` never runs it.

## Limitations

- Localhost console only. Production authentication and hosting hardening are not implemented.
- Run history is local SQLite storage, not a shared team database. Keep this localhost app private.
- Repairs need the linked Produck plugin while the hosted routes stay unbound. With only an API key, a live run stops with an error that names the unbound route.
- Produck cuts results at 50,000 characters. Lists are read in small pages, but a job log cannot be paged, so a longer one stops the run instead of being diagnosed from partial text.
- Automatic repairs are evidence-triggered and format-specific. General runtime/logic fixes still need developer review. See the file-support table below.
- The demo recording is supplied separately with the submission.

## Hackathon alignment

PipelineMedic targets the kickoff deck's useful end-to-end product, multi-service Produck search/execute, and reliability criteria. The no-key demo is a simulation. The live evidence is listed under Verified status.

## Built-in repair adapter

PipelineMedic uses Produck `search` to discover each route and its authorization status. Bindings vary by account. The table shows an example configuration.

| Operation | Hosted `auth_status` | Transport used |
| --- | --- | --- |
| Route discovery | n/a | hosted `search` |
| OSV query | public | hosted `execute` |
| Connected account, commit details, repair scope comparison | ready | hosted `execute` |
| Find a PR by its branch, after a lost response | public | hosted `execute` |
| Actions runs, jobs, job logs | connect_required | Produck app tools |
| File at the run commit | ready or connect_required | hosted `execute` or connected GitHub app tool |
| Create branch, commit file, open PR | varies by route | hosted `execute` or connected GitHub app tool |

When the hosted file route returns a wrapped GitHub file, PipelineMedic extracts the inner object and validates its Git blob SHA. If file or log evidence is incomplete or redirected, it can try a second read through a matching connected account. Write requests are never replayed automatically.

Produck app tools are served by Produck's own local MCP server (`produck mcp`, from the plugin). They use the same connected GitHub account. PipelineMedic never sees a GitHub token.

Safeguards:

- The added dependency is pinned, and that exact version is checked with OSV. Any known advisory blocks the repair.
- The source file SHA is checked again before publishing. PipelineMedic never retries a write. Produck's file tool may retry its own commit after a conflict, which can only touch the repair branch.
- Before the commit, the adapter confirms that the repair branch exists and holds the inspected file. Without this, the app tool would write to the default branch if the repair branch were missing.
- After the commit, a hosted comparison confirms that the branch is one commit ahead and that only the approved file changed. The published file must equal the approved patch.
- If the response to a write is lost, the adapter reads GitHub to learn what happened. If GitHub does not confirm the write, the run stops with an unknown outcome and cannot be resubmitted.
- File contents must match their Git SHA, and a commit must match the SHA that was requested.
- The hosted routes and the app tools must use the same GitHub account.
- CI counts as passed only when the workflow that failed succeeds on the repair commit and no other run on it fails.

## Truncated responses

Produck cuts a provider body at 50,000 characters before code inside hosted `execute` can read it. Projecting fields there cannot recover a cut body, so the request itself has to be small. Measured on 2026-12-31 for commit `6c71bd1`: reading the single commit was cut at 50,000 characters, because it includes file patches. Listing one commit from the same ref (`sha=<ref>`, `per_page=1`) never includes patches and returned 5,075 complete characters, so the adapter uses that. The adapter still projects results to the fields it needs, and still refuses any response marked `body_truncated`.

## Why hosted GitHub routes return HTTP 401

This is a route-binding gap in Produck's hosted router, not a GitHub permission problem or a bad API key. Checked on 2026-12-31:

- A missing or invalid API key returns `{"error":"unauthorized"}`. The failing routes return a different body with a valid key: `{"jsonrpc":"2.0","id":4,"error":{"code":-32000,"message":"access denied, not authenticated"}}`.
- The GitHub connection is active: hosted `GET /user`, `/user/repos` and `/repos/{owner}/{repo}/commits` return 200 with it.
- Every operation in GitHub's REST description was looked up with `getRoute`. For this connected account 10 managed routes are `ready`, all of them GET, and 1,262 are `connect_required`.
- The same connected account reads Actions runs, job logs and file contents, and creates branches, commits and PRs, through Produck's app tools.

Route availability changes over time. Run **Check live Produck integration** to see current results for your connected account.

Produck's dashboard also offers a custom service connection with a bearer token. It has not been tested here.

## Produck-driven workspace additions

Live mode can load up to 5 GitHub repositories and 10 failed runs on demand through Produck. Integrations includes an on-demand manifest audit: GitHub file retrieval plus OSV checks for at most 10 unique exact Python pins. Existing live repair stages continue through Produck (hosted router or explicitly configured Produck app bridge). No raw GitHub-token transport is added.

Investigations record logical provider operations, transport, outcome and timing, with a downloadable evidence report. Counts are not billed credits and exclude internal retry attempts. Demo reports are explicitly simulated. Reports exclude raw source and logs. Run records are checkpointed in `.local/runs.sqlite3`, excluded from Git. The latest 500 records are loaded after restart. Source patches and redacted log excerpts remain local, so treat the database as private project data. Interrupted investigations require a new investigation; interrupted publication is marked unknown and cannot be resubmitted automatically.

Checked live on 2026-12-31, read-only: 5 repositories and both failed runs were listed, and the audit of `demo/failing-dependency` checked its one exact pin. Failed runs are read in small pages, because ten in one response exceed Produck's 50,000-character limit. The audit of `main` checks nothing, because its `requirements.txt` uses version ranges.

These controls fail visibly if the relevant GitHub route remains connect_required. Adding features does not resolve hosted connection binding. No automatic polling or deliberate credit consumption is implemented.

Commit identity lookup uses Produck list-commits with sha=<ref> and per_page=1, avoiding full commit patches. Truncated responses are still rejected; an exact failed-run SHA must match the returned identity. Changed-file verification continues through the separate compare route.

## Judge walkthrough and review evidence

Start with [JUDGE_GUIDE.md](JUDGE_GUIDE.md) for the no-key demo, reference PR/CI links and live setup. [DEMO_SCRIPT.md](DEMO_SCRIPT.md) is a recording outline, not a video.

Each new investigation includes matching log lines with line numbers, the proposed file scope, dependency advisory results when available, and the distinction between static validation and actual repair-commit CI. Previous live repairs with passed CI can appear as historical context; they never auto-approve or auto-apply a new patch. No confidence percentage is invented.

Run history supports live/simulation filters and survives server restarts. Use `PIPELINEMEDIC_DB` to choose another database path (or `:memory:` for a disposable session). Back up the SQLite database with the server stopped. The database is ignored by Git and is not included in downloaded evidence reports. Historical reference links under Run history come from the existing README evidence; opening that page does not run a new repair or revalidate GitHub.


## Optional Docker sandbox

Python dependency proposals can now be checked against selected unittest files in two network-disabled, non-root Docker containers before publication. The app fetches immutable source files through Produck and compares original versus patched requirements with identical tests. Offline wheels are required. The result is separate from full GitHub CI; unavailable/mocked checks never count as passed container execution. See [SANDBOX.md](SANDBOX.md) for setup, resource restrictions, strict publication policy and limitations.

The default sample matches the offline wheel set in [SANDBOX.md](SANDBOX.md). It runs a synthetic import test. For live checks choose the actual test paths from the failed commit. A passing sandbox comparison only covers those tests. Use GitHub Actions to verify the full build.


## Multiple file types: inspection versus repair

PipelineMedic accepts one relative text source/config path per investigation. The file is fetched through Produck at the **failed run's immutable commit**, not automatically from main. `run_store.py` on main cannot be inspected against a demo commit where that file does not exist. Missing-path errors explain this distinction; the app never substitutes a different revision silently.

| File family | Inspection | Automatic proposal rules |
| --- | --- | --- |
| Python `.py`, `.pyw` | AST parsing without execution, backend Python version shown | Literal Python 2 print syntax named by a Python 3 CI error |
| JS/TS/JSX/TSX and other text source | Source read plus CI-log context; no local compiler/type checker | Developer review for general code changes |
| Strict JSON, including package.json | Strict parsing; duplicate keys/non-standard constants rejected | Trailing commas when the CI parse error names the file; string values preserved |
| JSONC/tsconfig/jsconfig | CI-log inspection; strict-JSON errors are not invented | Developer review |
| requirements*.txt/.in and requirements/ files | Text/dependency inspection | Missing allowlisted Python dependency, exact pin checked with OSV in live mode; include/option-based layouts require review |
| pyproject.toml | TOML parsing | Add an absent allowlisted dependency to a standard static `[project].dependencies` list; dynamic/Poetry/complex layouts require review |
| setup.cfg | INI parsing without interpolation | Add an absent allowlisted package to `[options].install_requires` |
| GitHub workflow YAML, Dockerfile, Makefile, simple shell | Source and CI-log inspection; no build/shell execution | Targeted npm build / pytest entrypoint correction; complex constructs are skipped |
| Other YAML, INI/TOML, XML/HTML/CSS, documentation and text source | Available static parser where applicable, otherwise CI-log context | Developer review when no bounded rule matches |

Tests, generated files and lockfiles are inspection-only. Path traversal, absolute paths, common secret files, binaries and oversized/partial input are rejected. A parser result proves only syntax under that parser, not working behavior or a passed build. Source is never imported/executed for inspection.

The demo selector offers format-specific examples, including a TypeScript inspection-only failure. `/api/file-support` advertises the actual backend capabilities and demo catalog. Restart the backend and refresh the page after updating; an older running backend shows an upgrade notice.

The existing Docker sandbox remains limited to requirements.txt dependency repairs with selected unittest snapshots. Broader source inspection does not expand sandbox execution automatically. Strict sandbox policy blocks repair types without a matching runtime adapter. Actual repair-commit CI remains necessary for every published repair.

New format rules are locally tested with fixtures. The recorded live PR/CI evidence above still covers only the original requirements.txt dependency repair; it is not live verification of these new rules.

Text inspection also accepts other extensions and extensionless files (for example Vue, Svelte, Terraform, Gemfile and custom configuration). Files must be UTF-8 text, at most 100 KB. Known binary/credential paths and control-byte content are blocked. Unknown formats get CI-log context without an invented parser or automatic patch. Restart the backend and hard-refresh the page after updating.
