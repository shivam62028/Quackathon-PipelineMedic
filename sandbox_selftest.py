"""Real Docker smoke checks, separate from mocked unit tests. Requires a built sandbox image."""
import asyncio
import json
import os
from sandbox_runner import DockerSandbox

CHECKS = '''import errno,os,socket,unittest
from pathlib import Path
class Isolation(unittest.TestCase):
    def test_nonroot_and_no_credentials(self):
        self.assertEqual(os.getuid(),65534)
        for key in ('PRODUCK_API_KEY','GITHUB_TOKEN','PIPELINEMEDIC_HOST_CANARY'):
            self.assertNotIn(key,os.environ)
        self.assertFalse(Path('/var/run/docker.sock').exists())
    def test_readonly_input_and_root(self):
        for path in ('/input/forbidden','/opt/pipelinemedic-write-probe'):
            with self.assertRaises(OSError) as caught:Path(path).write_text('blocked')
            self.assertEqual(caught.exception.errno,errno.EROFS)
    def test_network_and_privileges(self):
        status=Path('/proc/self/status').read_text()
        self.assertIn('NoNewPrivs:\\t1',status)
        self.assertEqual(int(next(line.split()[1] for line in status.splitlines() if line.startswith('CapEff:')),16),0)
        with self.assertRaises(OSError):
            with socket.create_connection(('1.1.1.1',443),timeout=1):pass
'''


async def main():
    os.environ['PIPELINEMEDIC_HOST_CANARY']='must-not-enter-container'
    runner=DockerSandbox()
    available=await runner.status()
    if not available['ready']:
        print(json.dumps({'state':'unavailable','message':available['message']}))
        return 2
    good=await runner.attempt({'requirements.txt':'','tests/test_isolation.py':CHECKS},available['image_id'])
    assert good['state']=='passed' and good['cleanup_confirmed'],good
    failure=await runner.attempt({'requirements.txt':'','tests/test_failure.py':'import unittest\nclass Failure(unittest.TestCase):\n    def test_failure(self):\n        self.fail("deliberate failure")\n'},available['image_id'])
    assert failure['state']=='failed' and failure['cleanup_confirmed'],failure
    timed=await runner.attempt({'requirements.txt':'','tests/test_timeout.py':'import time,unittest\nclass Slow(unittest.TestCase):\n    def test_slow(self):\n        time.sleep(100)\n'},available['image_id'],seconds=2)
    assert timed['state']=='timeout' and timed['cleanup_confirmed'],timed
    print(json.dumps({'state':'passed','image_id':available['image_id'],
                      'checks':['non-root','no forwarded credentials','read-only mounts/root','network disabled','no effective capabilities','no new privileges','failure verdict','timeout and cleanup'],
                      'note':'Runtime smoke checks, not validation of a real repair.'}))
    return 0


if __name__=='__main__':
    raise SystemExit(asyncio.run(main()))
