# Judge walkthrough

PipelineMedic investigates CI failures and proposes a narrow repair through Produck. A person reviews the patch before it creates a branch, commit and pull request. It never merges.

## Try it without credentials (about 2 minutes)

Requires Python 3.11+. In a fresh folder, follow the README installation commands and open http://127.0.0.1:8067. Run only one server on that port.

The workspace opens on a simulated pipeline. The jobs, durations and log preview illustrate the selected scenario. Analysis uses a local failure fixture. Repository inputs appear only in live mode. Detailed service traces and supporting log evidence are expandable.

1. Keep **Sample build** selected. Select a job to see its sample output, then click **Analyze failure**. The sample starts without entering any repository details.
2. Read the error and proposed diff, then expand **Supporting log lines & safety checks**. The cited line explains the repair. This is a simulation: it does not call GitHub, OSV or Produck.
3. Inspect the optional simulated HTTP 503/recovery trace. It demonstrates the UI; actual retry behavior is covered by mocked tests.
4. Try the npm and pytest scenarios. Unsupported failures in live mode escalate rather than inventing a repair.
5. Download the investigation evidence report. Open **Run history**, filter simulations, and reopen a run. Stop and restart the server; history remains on this computer.

## Inspect the recorded real repair

These links were already recorded in the project README. They are reference evidence, not a newly executed test or a live status promise.

- [Failed Demo CI run](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52857215150)
- [Repair PR #3](https://github.com/shivam62028/Quackathon-PipelineMedic/pull/3): inspect the Files changed tab for the one-line requirements repair.
- [Repaired pull-request CI run](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52863579839): inspect the commit and workflow results.
- [Repair PR #4](https://github.com/shivam62028/Quackathon-PipelineMedic/pull/4): the same one-line change was reviewed and merged into the demo branch by a person.
- [Passing post-merge run](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/53067268981): verifies the merged demo branch. This is not a run on `main`.

PR #4 showed two successful checks, and its only changed file was requirements.txt with the addition `httpx==0.29.0`. Its post-merge GitHub Actions run succeeded on 2027-01-01. This verifies the recorded repair, not a new repair from the latest local interface code.

The same links are available in the app's Run history page. Only the missing Python dependency case has previously recorded live evidence. The other guided cases are locally tested simulations.

## Run your own live repair

1. Supply your own Produck API key to the backend environment and connect GitHub in Produck. Do not enter a key into the repository or UI.
2. Set up the Produck plugin and local daemon as described in the README. While hosted Actions/file/write routes remain unbound, the adapter uses Produck's own app-tool bridge. It does not use a separate GitHub token.
3. In **Integrations**, click **Check live Produck integration**. Read each stage separately. Passing read checks does not prove writes work.
4. Use a repository you control with a failed workflow. **My repository** can load repositories and failed runs through Produck. Inspect a failed run and its supported target file.
5. Read the cited log, exact proposed version, OSV result and diff. Authorize publication only after reviewing the change.
6. Open the repair PR and choose **Check the repaired build**. A proposal is not a successful repair until the appropriate workflow passes on the repair commit.
7. Keep the PR open for human review. Download the evidence report to inspect provider transports, attempts and timing. Operation counts are not Produck credit counts.

## What to evaluate

- Real Produck hosted `search` discovers routes; hosted `execute` serves connected ready/public routes including OSV. Unbound GitHub routes can use Produck app tools. The timeline discloses transport.
- No fixture fallback in live mode. Authentication, route authorization, execution, complete evidence, publication and CI have separate statuses.
- Truncated evidence, stale source files, advisories and unsupported failure signatures stop repair publication.
- One approved file, exact patch readback, source SHA checks and human merge control. The allowlist and OSV are not a malware scan.
- Restart during publication never silently repeats the write. The operator must inspect remote state when the outcome is unknown.

## Current boundaries

This is a local prototype with bounded, deterministic repair rules, not a general LLM coding agent. GitHub + OSV demonstrate the multi-service workflow. Historical links can change or require access. No hosted production authentication or recorded submission video is included. An organizer's separate Resend 401 message is not proof of the cause of any GitHub error; inspect the actual service and stage.


## Optional isolated validation

For Python dependency proposals, expand the Docker sandbox section under the patch. Read [SANDBOX.md](SANDBOX.md) before running it. Missing Docker/wheels must be shown as unavailable/blocked, not as successful validation. A real comparison requires the same selected tests to fail with the original manifest and pass with the proposed manifest. It does not replace actual repair-commit CI. The published [Docker smoke-check job](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/53062404594) passed; it does not prove a live before/after repair comparison.


## Expanded file support walkthrough

After restarting the updated backend, try the pyproject.toml, setup.cfg, package.json, Python source, Dockerfile, Makefile and shell examples under **Sample build**. Each uses explicit fixtures and performs no external API calls. The TypeScript example demonstrates successful source inspection with developer escalation, not a fabricated patch.

In live mode, enter a relative path that exists at the selected failed run's commit. Python, JSON, TOML and INI files show static parser findings; JS/TS and other text source show CI-log context without claiming compilation. Unsupported logic changes, tests and generated lockfiles are never automatically rewritten. Read the README capability table before evaluating a new type. Existing live repair evidence does not verify all newly added formats.
