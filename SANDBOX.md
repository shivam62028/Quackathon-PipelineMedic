# Docker sandbox validation

The optional sandbox compares a Python dependency repair before opening a PR. It runs **selected unittest files**, not an entire GitHub Actions workflow. It does not support executing workflow YAML/npm repairs.

## What runs

1. For live investigations, PipelineMedic fetches the selected Python files and original requirements.txt through Produck at the failed commit SHA. It verifies their GitHub blob hashes and the original manifest identity.
2. It applies exactly the proposed manifest change. Tests and supporting files stay identical.
3. Two disposable containers run the original and patched snapshots separately. Each installs dependencies exclusively from local offline wheels, then runs unittest discovery in the selected tests folder.
4. A `passed` comparison requires a completed failing baseline and passing patched tests, with a nonzero test count. Dependency setup failures, missing results, timeouts and cleanup failures never count as a pass.
5. The result records the patch fingerprint, commit/file fingerprints, image ID, wheel fingerprints and bounded/redacted output. Full repair-commit GitHub CI still needs separate verification.

Only 1–11 selected Python files plus requirements.txt are included, with at least one `tests/test*.py`. Total source is limited to 300 KB, each file to 100 KB. Include supporting modules and package __init__.py files explicitly if tests need them. pytest-specific fixtures/plugins are not supported by this unittest runner.

## Runtime restrictions

- Linux Docker engine with CPU, memory, swap and PID limit support; the app refuses unsupported engines.
- Image pinned to its inspected image ID for a comparison; runtime image pulls are disabled.
- No external network, published ports, Docker socket, host home or workspace mounts.
- No Produck/GitHub/API credentials forwarded to the container. Explicitly selected repository files can still contain their own sensitive data; review them.
- Non-root UID/GID 65534, all capabilities dropped, no new privileges, default Docker seccomp policy.
- Read-only root filesystem, source snapshot and wheel directory. Writable scratch is bounded tmpfs only.
- One CPU, 256 MB memory without additional swap, 64 PIDs, 128 file descriptors.
- A 30-second host execution deadline per attempt; the trusted entrypoint also has a 40-second kill timer. Output is bounded and containers are force-removed afterwards.
- One sandbox validation at a time. No repository command is executed directly on the host.

Docker containers share a kernel and are **not VM isolation** or a guarantee against escapes, malicious packages or dishonest tests. Use a dedicated machine/VM and a trusted Docker installation for stronger separation. This remains a localhost prototype for repositories you control, not a public multi-tenant execution service. Docker daemon access is itself privileged.

## Setup on Windows

1. Install [Docker Desktop](https://docs.docker.com/desktop/setup/install/windows-install/) and start its Linux container engine. Installation and any required Windows/WSL changes are manual.
2. In PowerShell, from the project folder, build the trusted runner:

```powershell
docker build -t pipelinemedic-sandbox:1 ./sandbox
python sandbox_selftest.py
```

The build downloads the official Python base image. The context includes only the Dockerfile and trusted runner; repository tests and credentials are not baked into it. Build only trusted copies. The self-check executes real containers to exercise non-root access, absent host credentials, read-only mounts/root, disabled network, dropped privileges, a failing test, timeout and cleanup. It is separate from validating a real repair.

If Docker is absent or stopped, the app reports `unavailable` and the self-check exits without claiming success. No host execution fallback exists.

## Offline packages for dependency repairs

Package installation during a sandbox run has no network access. You must first obtain and review compatible wheels on the host (or copy them from an approved source). Only exact manifest pins are accepted; editable installs, URLs, pip options and version ranges are blocked.

For the existing **Linux x86-64 / Python 3.11** failed-run example, prepare the wheels for these exact proposed pins:

```powershell
New-Item -ItemType Directory -Force .local\sandbox-wheels
python -m pip download --only-binary=:all: --platform manylinux2014_x86_64 --python-version 311 --implementation cp --abi cp311 --dest .local\sandbox-wheels "idna==3.22" "httpx==0.29.0"
```

This downloads wheel archives and their dependencies; it does not install repository dependencies into Windows. If a version is unavailable, the download must fail visibly. Do not silently substitute a different version: update/review the proposal through the normal repair process. Different repairs need their own exact packages; ARM64 requires compatible ARM64 wheels and image. Keep only reviewed regular `.whl` files in that folder, without symlinks. The app rejects unsupported contents or wheel sets over 256 MB. The entire set is fingerprinted; changes during a comparison invalidate the result.

## Use in PipelineMedic

1. Restart the backend after updating the code; refresh the browser.
2. Analyze a Python dependency failure. Under the proposed patch, expand **Optional: test the patch in a Docker sandbox**.
3. Click **Check Docker setup**. Select the test/support file paths from the failed commit; for the existing example use `tests/test_url.py`.
4. Click **Run isolated test comparison**. Read both the original and patched results and their cleanup status.
5. Review the patch and approve a PR only when ready. Check its actual GitHub Actions build separately.

Demo mode uses synthetic import-test input. If Docker executes it, that is real container execution on synthetic input, not proof against a real repository.

## Publication policy

By default sandbox validation is optional: a run with no sandbox result or an unavailable runtime can still follow the existing human-approved publication flow, with an explicit warning. An attempted failed/blocked/incomplete comparison blocks publication until it is resolved and validated again. A passed result must match the exact patch fingerprint.

For mandatory pre-publication sandbox validation, start the backend with:

```powershell
$env:PIPELINEMEDIC_REQUIRE_SANDBOX = "1"
.\Start-PipelineMedic.cmd
```

Strict mode blocks publication without a matching passed comparison, including when Docker is unavailable. Workflow-command repairs cannot be published under strict mode because this Python sandbox does not validate them. Human approval, source checks and full repair CI remain separate requirements.

Validation history persists locally. A server restart changes an unfinished sandbox check to `interrupted`, never to passed. The new `sandbox-runtime` GitHub Actions job builds the runner and runs the real smoke checks after the workflow is pushed; mocked unit tests alone do not prove container isolation.

## Verification status for this change

Local unit/lifecycle tests and API tests use mocks for Docker. Docker Desktop is installed and its engine was observed running. The restricted agent process cannot access Docker's engine pipe, so a local self-check and live before/after dependency comparison remain **unverified here**. The [published sandbox-runtime GitHub Actions job](https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/53062404594) passed its real container smoke checks on Linux. This checks isolation, failure, timeout and cleanup, not a live repository repair. Run a live before/after comparison before claiming that separate result.
