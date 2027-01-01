"""Docker-only validation of a bounded Python snapshot. Never executes repository code on the host."""
from __future__ import annotations
import asyncio
import hashlib
import json
import os
from pathlib import Path, PurePosixPath
import re
import shutil
import tempfile
import time
import uuid

ROOT = Path(__file__).resolve().parent
IMAGE = 'pipelinemedic-sandbox:1'
MAX_FILES, MAX_BYTES, MAX_OUTPUT = 12, 300_000, 32_768
POLICY = {'network': 'none', 'user': '65534:65534', 'read_only_root': True,
          'capabilities': 'all dropped', 'no_new_privileges': True,
          'memory_mb': 256, 'cpus': 1, 'pids': 64, 'seconds_per_attempt': 30,
          'writable_mb': 128, 'host_credentials_forwarded': False}


class SandboxError(ValueError):
    pass


def source_path(value):
    if not isinstance(value, str): raise SandboxError("Source path must be text.")
    path = PurePosixPath(value)
    if (not isinstance(value, str) or len(value) > 180 or '\\' in value or
            not re.fullmatch(r'[A-Za-z0-9_-]+(?:/[A-Za-z0-9_.-]+)*\.py', value) or
            path.is_absolute() or any(part in ('.', '..') or part.startswith('.') for part in path.parts)):
        raise SandboxError('Use relative Python file paths, without hidden folders or traversal.')
    return value


def snapshot(files):
    if not isinstance(files, dict) or not 2 <= len(files) <= MAX_FILES:
        raise SandboxError('Snapshot must contain requirements.txt and up to 11 selected Python files.')
    if 'requirements.txt' not in files or not any(re.fullmatch(r'tests/(?:[\w-]+/)*test[\w-]*\.py', p) for p in files):
        raise SandboxError('Select at least one tests/test*.py file.')
    total = 0
    for path, data in files.items():
        if path != 'requirements.txt': source_path(path)
        if not isinstance(data, str): raise SandboxError('Snapshot files must be UTF-8 text.')
        size = len(data.encode('utf-8')); total += size
        if size > 100_000: raise SandboxError('A selected file exceeds 100 KB.')
    if total > MAX_BYTES: raise SandboxError('Selected snapshot exceeds 300 KB.')
    for line in files['requirements.txt'].splitlines():
        line = line.strip()
        if line and not line.startswith('#') and not re.fullmatch(r'[A-Za-z0-9][A-Za-z0-9_.-]*==[A-Za-z0-9][A-Za-z0-9.+!-]*', line):
            raise SandboxError('Offline sandbox requires exact package==version pins; URLs, options and ranges are blocked.')
    return files


def patch_digest(run):
    identity = {key: run.get(key) for key in ('repo', 'file_path')}
    identity.update(head_sha=run.get('github_evidence', {}).get('head_sha'),
                    patched=(run.get('diagnosis') or {}).get('patched'))
    return hashlib.sha256(json.dumps(identity, sort_keys=True).encode()).hexdigest()


def client_environment():
    # These configure the Docker client only. None are passed as container -e arguments.
    allowed = {'PATH', 'SYSTEMROOT', 'COMSPEC', 'TEMP', 'TMP', 'HOME', 'USERPROFILE',
               'DOCKER_HOST', 'DOCKER_CONTEXT', 'DOCKER_CONFIG', 'DOCKER_TLS_VERIFY', 'DOCKER_CERT_PATH'}
    return {k: v for k, v in os.environ.items() if k.upper() in allowed}


async def command(executable, args, timeout=10):
    """Drain output without retaining an unbounded stream. Never invokes a shell."""
    process = await asyncio.create_subprocess_exec(executable, *args, env=client_environment(),
                stdout=asyncio.subprocess.PIPE, stderr=asyncio.subprocess.STDOUT)
    head, tail, size = bytearray(), bytearray(), 0

    async def collect():
        nonlocal size
        while True:
            chunk = await process.stdout.read(4096)
            if not chunk: break
            size += len(chunk)
            if len(head) < MAX_OUTPUT // 2: head.extend(chunk[:MAX_OUTPUT // 2 - len(head)])
            tail.extend(chunk)
            if len(tail) > MAX_OUTPUT // 2: del tail[:-MAX_OUTPUT // 2]
        await process.wait()

    timed_out = False
    try:
        await asyncio.wait_for(collect(), timeout)
    except asyncio.TimeoutError:
        timed_out = True
        if process.returncode is None: process.kill()
        await process.wait()
    except BaseException:
        if process.returncode is None: process.kill()
        await process.wait()
        raise
    # For small output, tail contains the entire stream, avoiding duplicate head/tail text.
    output = bytes(tail) if size <= MAX_OUTPUT // 2 else bytes(head) + (b'\n[output truncated]\n' if size > MAX_OUTPUT else b'') + bytes(tail[-min(size-len(head), len(tail)):])
    return {'code': process.returncode, 'timeout': timed_out,
            'output': output.decode('utf-8', errors='replace'), 'truncated': size > MAX_OUTPUT}


class DockerSandbox:
    def __init__(self, docker=None):
        self.docker = docker or shutil.which('docker')
        if not self.docker and os.name == 'nt':
            candidate = Path(os.environ.get('ProgramFiles', r'C:\Program Files')) / 'Docker/Docker/resources/bin/docker.exe'
            if candidate.is_file(): self.docker = str(candidate)
        self.wheels = ROOT / '.local' / 'sandbox-wheels'

    async def status(self):
        base = {'runtime': 'docker', 'image': IMAGE, 'policy': POLICY,
                'scope': 'Selected Python unittest files, not the full GitHub Actions workflow.'}
        if not self.docker:
            return {**base, 'ready': False, 'message': 'Docker is not installed or not on PATH. See SANDBOX.md.'}
        try:
            info = await command(self.docker, ['info', '--format', '{{json .}}'])
            if info['code'] != 0 or info['timeout']:
                return {**base, 'ready': False, 'message': 'Docker engine is unavailable. Start Docker Desktop with Linux containers.'}
            capabilities = json.loads(info['output'])
            if capabilities.get('OSType') != 'linux':
                return {**base, 'ready': False, 'message': 'The sandbox requires a Linux Docker engine.'}
            if not all(capabilities.get(key) is True for key in ('MemoryLimit','SwapLimit','CpuCfsQuota','PidsLimit')):
                return {**base, 'ready':False, 'message':'Docker cannot enforce all required CPU/memory/swap/PID limits. Validation is blocked.'}
            image = await command(self.docker, ['image', 'inspect', IMAGE, '--format', '{{.Id}}'])
            ident = image['output'].strip()
            if image['code'] or not re.fullmatch(r'sha256:[0-9a-f]{64}', ident):
                return {**base, 'ready': False, 'message': 'Build the sandbox image first: docker build -t '+IMAGE+' ./sandbox'}
            return {**base, 'ready': True, 'image_id': ident, 'message': 'Docker image is available. No repository tests have run.'}
        except (OSError, ValueError, NotImplementedError):
            return {**base, 'ready': False, 'message': 'Docker could not be inspected. See SANDBOX.md.'}

    def wheel_directory(self, needed):
        if not needed: return None
        root = self.wheels.resolve()
        if not root.is_relative_to(ROOT.resolve()) or not root.is_dir():
            raise SandboxError('Supply compatible offline wheels in .local/sandbox-wheels. No packages are downloaded during validation.')
        files = list(root.iterdir())
        if not files or len(files) > 100:
            raise SandboxError('Offline wheel folder must contain 1–100 reviewed wheel files.')
        total = 0
        for item in files:
            if item.is_symlink() or not item.resolve().is_relative_to(root) or not item.is_file() or item.suffix != '.whl':
                raise SandboxError('Wheel folder must contain only regular .whl files, without symlinks.')
            total += item.stat().st_size
        if total > 256 * 1024 * 1024: raise SandboxError('Offline wheels exceed 256 MB.')
        return root

    def wheel_manifest(self, before, after):
        needed = any(line.strip() and not line.lstrip().startswith('#') for files in (before,after) for line in files['requirements.txt'].splitlines())
        directory = self.wheel_directory(needed)
        return {item.name:hashlib.sha256(item.read_bytes()).hexdigest() for item in sorted(directory.iterdir())} if directory else {}

    def arguments(self, name, source, wheels, image_id):
        args = ['create', '--name', name, '--pull=never', '--network=none', '--read-only',
                '--user=65534:65534', '--cap-drop=ALL', '--security-opt=no-new-privileges:true',
                '--pids-limit=64', '--memory=256m', '--memory-swap=256m', '--cpus=1',
                '--ulimit=nofile=128:128', '--ipc=none', '--log-driver=none',
                '--tmpfs=/tmp:rw,noexec,nosuid,nodev,size=16m,mode=1777',
                '--tmpfs=/work:rw,nosuid,nodev,size=128m,mode=1777']
        for host, target in [(source, '/input')] + ([(wheels, '/wheels')] if wheels else []):
            if ',' in str(host): raise SandboxError('Docker bind source cannot contain a comma.')
            args += ['--mount', f'type=bind,source={host},destination={target},readonly']
        return args + [image_id]

    async def attempt(self, files, image_id, seconds=30):
        snapshot(files)
        wheels = self.wheel_directory(any(line.strip() and not line.lstrip().startswith('#') for line in files['requirements.txt'].splitlines()))
        name = 'pipelinemedic-sandbox-' + uuid.uuid4().hex
        result = {'container': name, 'state': 'error', 'image_id': image_id}
        with tempfile.TemporaryDirectory(prefix='pipelinemedic-sandbox-') as directory:
            root = Path(directory); root.chmod(0o755)
            for path, data in files.items():
                target = root / path; target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(data, encoding='utf-8', newline='\n'); target.chmod(0o644)
                for parent in target.parents:
                    if parent == root.parent: break
                    parent.chmod(0o755)
            try:
                created = await command(self.docker, self.arguments(name, root, wheels, image_id), timeout=15)
                if created['code'] != 0 or created['timeout']:
                    result.update(message='Container could not be created with the required restrictions.', log=created['output'])
                else:
                    executed = await command(self.docker, ['start', '--attach', name], timeout=seconds)
                    result.update(log=executed['output'], output_truncated=executed['truncated'])
                    if executed['timeout']:
                        result.update(state='timeout', message='Container exceeded its execution time limit.')
                    else:
                        summaries = [line.split(' ', 1)[1] for line in executed['output'].splitlines() if line.startswith('PIPELINEMEDIC_RESULT ')]
                        report = json.loads(summaries[-1]) if summaries else {}
                        # Read exit status from Docker, not untrusted printed test text.
                        inspected = await command(self.docker, ['inspect', '--format', '{{json .State}}', name])
                        state = json.loads(inspected['output']) if inspected['code'] == 0 else {}
                        code = state.get('ExitCode')
                        valid = not state.get('Running', True) and not state.get('OOMKilled', True) and code == report.get('exit_code')
                        if valid and report.get('stage') == 'tests' and isinstance(report.get('tests'), int) and report['tests'] > 0 and code in (0, 12):
                            result.update(state='passed' if code == 0 and report.get('success') is True else 'failed', tests=report['tests'], exit_code=code)
                        else:
                            result.update(state='blocked', message=report.get('message', 'The container did not return a complete test result.'), exit_code=code)
            except (OSError, ValueError) as exc:
                result.update(state='error', message=str(exc)[:500])
            finally:
                try:
                    removed = await asyncio.shield(command(self.docker, ['rm', '--force', name]))
                    result['cleanup_confirmed'] = removed['code'] == 0
                except OSError:
                    result['cleanup_confirmed'] = False
                if not result['cleanup_confirmed']:
                    result.update(state='error', message='Container removal was not confirmed. Inspect '+name+' in Docker.')
        return result

    async def validate(self, before, after):
        started = time.monotonic()
        snapshot(before); snapshot(after)
        if before.keys() != after.keys() or any(before[p] != after[p] for p in before if p != 'requirements.txt'):
            raise SandboxError('Sandbox comparison may change only requirements.txt. Tests must be identical.')
        available = await self.status()
        if not available['ready']:
            return {'state': 'unavailable', 'message': available['message'], 'policy': POLICY}
        try:
            wheels = self.wheel_manifest(before, after)
            baseline = await self.attempt(before, available['image_id'])
            patched = await self.attempt(after, available['image_id']) if baseline['state'] in ('passed', 'failed') else None
        except SandboxError as exc:
            return {'state': 'blocked', 'message': str(exc), 'policy': POLICY}
        state = ('passed' if baseline['state'] == 'failed' and patched and patched['state'] == 'passed' else
                 'not_reproduced' if baseline['state'] == 'passed' else
                 patched['state'] if patched else baseline['state'])
        if self.wheel_manifest(before, after) != wheels:
            state = 'blocked'
        return {'state': state, 'wheel_sha256':wheels, 'baseline': baseline, 'patched': patched, 'image_id': available['image_id'],
                'policy': POLICY, 'elapsed_ms': round((time.monotonic()-started)*1000),
                'message': 'Selected tests failed before the patch and passed after it.' if state == 'passed' else
                           'No validated failing-to-passing comparison. Inspect the test results.',
                'note': 'A limited snapshot test, not the full workflow or a guarantee against container escapes or malicious tests.'}
