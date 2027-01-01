"""Trusted container entrypoint. Repository code executes only in this container."""
import json
import os
from pathlib import Path
import subprocess
import sys

RESULT = 'PIPELINEMEDIC_RESULT '


def finish(stage, code, **details):
    print('\n' + RESULT + json.dumps({'stage': stage, 'exit_code': code, **details}), flush=True)
    raise SystemExit(code)


def command(args):
    # Limit disk use by command logs; the container itself has a bounded tmpfs.
    with open('/work/command.log', 'wb') as output:
        def limits():
            import resource
            resource.setrlimit(resource.RLIMIT_FSIZE, (32 * 1024 * 1024, 32 * 1024 * 1024))
        process = subprocess.run(args, stdout=output, stderr=subprocess.STDOUT, env={
            'PATH': os.environ['PATH'], 'HOME': '/tmp', 'PIP_NO_INDEX': '1',
            'PIP_DISABLE_PIP_VERSION_CHECK': '1', 'PYTHONDONTWRITEBYTECODE': '1',
        }, preexec_fn=limits)
    data = Path('/work/command.log').read_bytes()
    print(data[-16000:].decode('utf-8', errors='replace'), flush=True)
    return process.returncode


if Path('/input/requirements.txt').read_text().strip():
    code = command([sys.executable, '-I', '-m', 'pip', 'install', '--no-index',
                    '--only-binary=:all:', '--find-links=/wheels', '--no-cache-dir',
                    '--target=/work/deps', '-r', '/input/requirements.txt'])
    if code:
        finish('dependencies', 10, message='Offline dependency installation failed. Supply compatible wheels.')

# Isolated mode ignores inherited Python paths. Trusted stdlib is imported before repository paths.
script = '''import json,sys,unittest
sys.path[:0] = ['/work/deps', '/input']
suite = unittest.defaultTestLoader.discover('/input/tests', pattern='test*.py')
result = unittest.TextTestRunner(verbosity=2).run(suite)
with open('/work/tests.json', 'w') as report:
    json.dump({'tests':result.testsRun,'success':result.wasSuccessful()}, report)
sys.exit(0 if result.wasSuccessful() and result.testsRun else 1)
'''
code = command([sys.executable, '-I', '-c', script])
try:
    result = json.loads(Path('/work/tests.json').read_text())
except (OSError, ValueError):
    finish('tests', 13, message='Test process did not produce a complete result.')
if not result.get('tests'):
    finish('tests', 11, tests=0, success=False, message='No tests executed.')
finish('tests', 0 if code == 0 and result.get('success') else 12,
       tests=result['tests'], success=code == 0 and bool(result.get('success')))
