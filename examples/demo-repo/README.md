# PipelineMedic demonstration fixture

Copy this directory into a fresh repository you own, enable GitHub Actions, and push. The initial run should fail because httpx is missing. Use PipelineMedic to inspect the actual failing run, propose adding httpx, review package provenance and approve an isolated repair PR. Verify the PR CI becomes green before merging manually. This folder is only a template; no public repository, PR, or remote run has been created.
