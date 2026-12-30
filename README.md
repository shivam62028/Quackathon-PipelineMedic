# PipelineMedic demonstration fixture

`tests/test_url.py` imports httpx, but `requirements.txt` does not list it, so Demo CI fails on purpose. PipelineMedic inspects that failed run, proposes the missing dependency and opens a repair PR against this branch. A person decides whether to merge.

The live copy is the `demo/failing-dependency` branch of shivam62028/Quackathon-PipelineMedic. That branch holds only this fixture, so the application CI on `main` is unaffected.
