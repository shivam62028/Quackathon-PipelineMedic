"""Non-secret fingerprint used to detect a stale backend after editing local code."""
import hashlib
from pathlib import Path

ROOT = Path(__file__).resolve().parent
FILES = ('app.py', 'file_support.py', 'github_flow.py', 'produck_apps.py',
         'run_store.py', 'sandbox_runner.py', 'sandbox_snapshot.py',
         'runtime_identity.py', 'static/app.js', 'static/index.html', 'static/style.css')


def build_id():
    digest = hashlib.sha256()
    for name in FILES:
        digest.update(name.encode() + b'\0')
        digest.update((ROOT / name).read_bytes().replace(b'\r\n', b'\n'))
    return digest.hexdigest()[:16]


# Capture once, when the backend starts; do not recompute from disk per request.
LOADED_BUILD = build_id()
