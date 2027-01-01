"""Create a minimal snapshot from immutable GitHub files fetched through Produck."""
import base64
import difflib
import hashlib
import re
from sandbox_runner import SandboxError, snapshot, source_path


def decode_file(data):
    if not isinstance(data, dict) or data.get('encoding') != 'base64' or not isinstance(data.get('content'), str):
        raise SandboxError('Expected a complete base64 GitHub file.')
    try:
        raw = base64.b64decode(re.sub(r'\s', '', data['content']), validate=True)
        if len(raw) > 100_000: raise SandboxError('A sandbox source file exceeds 100 KB.')
        actual = hashlib.sha1(b'blob %d\0' % len(raw) + raw).hexdigest()
        if actual != data.get('sha') or data.get('size', len(raw)) != len(raw):
            raise SandboxError('Snapshot file does not match its GitHub SHA/size.')
        return raw.decode('utf-8')
    except (UnicodeError, ValueError) as exc:
        raise SandboxError('Snapshot source is not complete UTF-8 content with a valid SHA.') from exc


async def prepare(run, paths, flow=None):
    diagnosis = run.get('diagnosis') or {}
    if run['file_path'] != 'requirements.txt' or diagnosis.get('category') != 'Missing Python dependency' or not diagnosis.get('eligible'):
        raise SandboxError('This sandbox supports Python dependency repairs and unittest snapshots. Workflow-command execution is not supported.')
    if not paths or len(paths) > 11 or len(set(paths)) != len(paths):
        raise SandboxError('Choose 1–11 unique Python file paths, including tests/test*.py.')
    for path in paths: source_path(path)
    patched = diagnosis['patched']
    if run['mode'] == 'demo':
        added = diagnosis.get('added') or {}
        # Generate a tiny import test. This is synthetic input, although Docker execution is real.
        modules = {'httpx':'httpx', 'fastapi':'fastapi', 'requests':'requests', 'pytest':'pytest',
                   'pydantic':'pydantic', 'PyYAML':'yaml', 'python-dotenv':'dotenv'}
        module = modules.get(added.get('name'))
        pin = f"{added.get('name')}=={added.get('version')}"
        if not module or patched.splitlines().count(pin) != 1:
            raise SandboxError('Demo dependency is not supported by the sandbox fixture.')
        original = '\n'.join(line for line in patched.splitlines() if line != pin) + '\n'
        before = {'requirements.txt': original, 'tests/test_import.py':
                  'import unittest, importlib\nclass ImportTest(unittest.TestCase):\n    def test_import(self):\n        importlib.import_module('+repr(module)+')\n'}
        source = {'kind': 'synthetic demo input', 'note': 'Real Docker execution, not real GitHub CI.'}
    else:
        evidence = run.get('github_evidence') or {}
        ref = evidence.get('head_sha', '')
        if not re.fullmatch(r'[0-9a-f]{40}', ref): raise SandboxError('No immutable failed-commit SHA is available. Inspect a fresh live run.')
        owner, repo = run['repo'].split('/')
        before = {}
        for path in ['requirements.txt', *paths]:
            data = await flow.call('file', {'owner':owner, 'repo':repo, 'path':path}, query={'ref':ref})
            before[path] = decode_file(data)
            if path == 'requirements.txt' and data['sha'] != evidence.get('sha'):
                raise SandboxError('The dependency manifest differs from the inspected file.')
        source = {'kind':'immutable GitHub snapshot', 'commit':ref,
                  'files':{path:hashlib.sha256(text.encode()).hexdigest() for path,text in before.items()}}
    diff = ''.join(difflib.unified_diff(before['requirements.txt'].splitlines(True), patched.splitlines(True),
                                      fromfile='a/requirements.txt', tofile='b/requirements.txt'))
    if diff != diagnosis.get('diff'): raise SandboxError('The snapshot does not match the approved patch.')
    after = {**before, 'requirements.txt':patched}
    snapshot(before); snapshot(after)
    return before, after, source
