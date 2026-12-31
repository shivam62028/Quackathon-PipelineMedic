# Judge walkthrough

PipelineMedic investigates CI failures and proposes a narrow repair through Produck. A person reviews the patch before it creates a branch, commit and pull request. It never merges.

## Try it without credentials (about 2 minutes)

Requires Python 3.11+. In a fresh folder, follow the README installation commands and open http://127.0.0.1:8067. Run only one server on that port.

1. Keep **Demo workspace** selected. Choose **Missing Python dependency** and click **Investigate failure**.
2. Read the error, proposed diff and **Evidence for your review**. The cited line explains the repair. This is a simulation: it does not call GitHub, OSV or Produck.
3. Inspect the optional simulated HTTP 503/recovery trace. It demonstrates the UI; actual retry behavior is covered by mocked tests.
4. Try the npm and pytest scenarios. Unsupported failures in live mode escalate rather than inventing a repair.
5. Download the investigation evidence report. Open **Run history**, filter simulations, and reopen a run. Stop and restart the server; history remains on this computer.

## Inspect the recorded real repair

These links were already recorded in the project README. They are reference evidence, not a newly executed test or a live status promise.

- [Failed Demo CI run](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52857215150)
- [Repair PR #3](https://github.com/shivam62028/Quackathon-PipelineMedic/pull/3): inspect the Files changed tab for the one-line requirements repair.
- [Repaired pull-request CI run](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52863579839): inspect the commit and workflow results.

PR #3 was inspected again in GitHub on 2026-12-31: it was open, showed two successful checks, and its only changed file was requirements.txt with the addition `httpx==0.29.0`. This verifies the recorded repair, not a new repair from the latest local code.

The same links are available in the app's History page. Only the missing Python dependency case has previously recorded live evidence. The other two cases are locally tested simulations.

## Run your own live repair

1. Supply your own Produck API key to the backend environment and connect GitHub in Produck. Do not enter a key into the repository or UI.
2. Set up the Produck plugin and local daemon as described in the README. While hosted Actions/file/write routes remain unbound, the adapter uses Produck's own app-tool bridge. It does not use a separate GitHub token.
3. In **Integrations**, click **Check live Produck integration**. Read each stage separately. Passing read checks does not prove writes work.
4. Use a repository you control with a failed workflow. **Live repository** can load repositories and failed runs through Produck. Inspect a failed run and its supported target file.
5. Read the cited log, exact proposed version, OSV result and diff. Authorize publication only after reviewing the change.
6. Open the repair PR and choose **Check repair CI**. A proposal is not a successful repair until the appropriate workflow passes on the repair commit.
7. Keep the PR open for human review. Download the evidence report to inspect provider transports, attempts and timing. Operation counts are not Produck credit counts.

## What to evaluate

- Real Produck hosted `search` discovers routes; hosted `execute` serves connected ready/public routes including OSV. Unbound GitHub routes can use Produck app tools. The timeline discloses transport.
- No fixture fallback in live mode. Authentication, route authorization, execution, complete evidence, publication and CI have separate statuses.
- Truncated evidence, stale source files, advisories and unsupported failure signatures stop repair publication.
- One approved file, exact patch readback, source SHA checks and human merge control. The allowlist and OSV are not a malware scan.
- Restart during publication never silently repeats the write. The operator must inspect remote state when the outcome is unknown.

## Current boundaries

This is a local prototype with three deterministic repair rules, not a general LLM coding agent. GitHub + OSV demonstrate the multi-service workflow. Historical links can change or require access. No hosted production authentication or recorded submission video is included. An organizer's separate Resend 401 message is not proof of the cause of any GitHub error; inspect the actual service and stage.
