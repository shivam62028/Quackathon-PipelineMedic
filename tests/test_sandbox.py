"""Sandbox policy and mocked lifecycle tests; Docker integration has a separate self-check."""
import asyncio
import base64
import hashlib
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch
import app as application
from run_store import RunStore
from sandbox_runner import DockerSandbox, SandboxError, client_environment, patch_digest, snapshot, source_path
from sandbox_snapshot import decode_file, prepare
from tests.support import TestClient

IMAGE_ID = 'sha256:' + 'a' * 64
HEAD = 'b' * 40
BASIC = {'requirements.txt':'', 'tests/test_example.py':'import unittest\n'}


def response(code=0, output='', timeout=False):
    return {'code':code, 'output':output, 'timeout':timeout, 'truncated':False}


def blob(text):
    raw=text.encode()
    return {'encoding':'base64', 'content':base64.b64encode(raw).decode(),
            'sha':hashlib.sha1(b'blob %d\0' % len(raw)+raw).hexdigest(), 'size':len(raw)}


class SnapshotTests(unittest.TestCase):
    def test_rejects_unsafe_paths_and_dependency_options(self):
        for value in ('../test.py','/tmp/test.py','tests/../../test.py','tests\\test_x.py','.env','a/.git/test.py',None):
            with self.assertRaises(SandboxError):source_path(value)
        for req in ('-r other.txt','thing>=1','pkg @ https://example.com/p.whl','--index-url https://example.com'):
            with self.assertRaises(SandboxError):snapshot({**BASIC,'requirements.txt':req})
        snapshot({**BASIC,'requirements.txt':'# comment\nhttpx==0.29.0\n'})

    def test_requires_tests_and_bounds_snapshot_size(self):
        with self.assertRaises(SandboxError):snapshot({'requirements.txt':'','app.py':'pass'})
        with self.assertRaises(SandboxError):snapshot({**BASIC,'app.py':'a'*100001})

    def test_rejects_incomplete_or_wrong_git_blobs(self):
        self.assertEqual(decode_file(blob('content')), 'content')
        for data in ({**blob('x'),'sha':'a'*40}, {**blob('x'),'size':100}, {'encoding':'utf-8','content':'x'}):
            with self.assertRaises(SandboxError):decode_file(data)

    def test_demo_snapshot_is_explicitly_synthetic(self):
        run={'mode':'demo','file_path':'requirements.txt','diagnosis':application.diagnose("ModuleNotFoundError: No module named 'fastapi'",'requirements.txt','uvicorn==0.30.0\n')}
        before,after,source=asyncio.run(prepare(run,['tests/test_url.py']))
        self.assertEqual(source['kind'],'synthetic demo input')
        self.assertEqual(before['tests/test_import.py'],after['tests/test_import.py'])
        self.assertIn('importlib.import_module',before['tests/test_import.py'])

    def test_live_snapshot_uses_failed_commit_and_keeps_tests_identical(self):
        async def check():
            original='idna==3.22\n'
            run={'mode':'live','repo':'o/r','file_path':'requirements.txt','diagnosis':application.diagnose("ModuleNotFoundError: No module named 'httpx'",'requirements.txt',original),
                 'github_evidence':{'head_sha':HEAD,'sha':blob(original)['sha']}}
            flow=type('Flow',(),{'call':AsyncMock(side_effect=[blob(original),blob('import unittest\n')])})()
            before,after,source=await prepare(run,['tests/test_url.py'],flow)
            self.assertEqual(before['tests/test_url.py'],after['tests/test_url.py'])
            self.assertEqual(source['commit'],HEAD)
            self.assertTrue(all(call.kwargs['query']=={'ref':HEAD} for call in flow.call.call_args_list))
            run['diagnosis']['diff']='changed'
            flow.call=AsyncMock(side_effect=[blob(original),blob('import unittest\n')])
            with self.assertRaises(SandboxError):await prepare(run,['tests/test_url.py'],flow)
        asyncio.run(check())


class ContainerTests(unittest.TestCase):
    def test_restrictions_and_no_credential_environment(self):
        runner=DockerSandbox(docker='docker')
        args=runner.arguments('pipelinemedic-sandbox-test',Path('/snapshot'),None,IMAGE_ID)
        for flag in ('--network=none','--read-only','--user=65534:65534','--cap-drop=ALL','--security-opt=no-new-privileges:true','--memory=256m','--memory-swap=256m','--cpus=1','--pids-limit=64','--pull=never'):
            self.assertIn(flag,args)
        self.assertTrue(any('destination=/input,readonly' in value for value in args))
        self.assertNotIn('--privileged',args)
        self.assertNotIn('/var/run/docker.sock',' '.join(args))
        with patch.dict(os.environ,{'PRODUCK_API_KEY':'secret','GITHUB_TOKEN':'secret','ANTHROPIC_API_KEY':'secret'}):
            self.assertTrue(all(key not in client_environment() for key in ('PRODUCK_API_KEY','GITHUB_TOKEN','ANTHROPIC_API_KEY')))

    def test_missing_or_unrestricted_engine_is_unavailable(self):
        async def check():
            runner=DockerSandbox(docker='missing');runner.docker=None
            self.assertFalse((await runner.status())['ready'])
            with patch('sandbox_runner.command',AsyncMock(return_value=response(output=json.dumps({'OSType':'linux','MemoryLimit':False,'SwapLimit':True,'CpuCfsQuota':True,'PidsLimit':True})))):
                runner.docker='docker'
                self.assertFalse((await runner.status())['ready'])
        asyncio.run(check())

    def test_ready_status_uses_engine_json_names_and_records_image_identity(self):
        async def check():
            runner=DockerSandbox(docker='docker')
            info={'OSType':'linux','MemoryLimit':True,'SwapLimit':True,'CpuCfsQuota':True,'PidsLimit':True}
            with patch('sandbox_runner.command',AsyncMock(side_effect=[response(output=json.dumps(info)),response(output=IMAGE_ID)])) as calls:
                result=await runner.status()
            self.assertTrue(result['ready'])
            self.assertEqual(result['image_id'],IMAGE_ID)
            self.assertEqual(calls.call_args_list[0].args[1],['info','--format','{{json .}}'])
        asyncio.run(check())

    def attempt(self, *, timed_out=False, cleanup=0, exit_code=0, summary=True):
        async def check():
            runner=DockerSandbox(docker='docker')
            calls=[]
            async def execute(executable,args,timeout=10):
                calls.append(args)
                if args[0]=='create':return response(output='container-id')
                if args[0]=='start':return response(output=('PIPELINEMEDIC_RESULT '+json.dumps({'stage':'tests','exit_code':0,'tests':1,'success':True}) if summary else 'untrusted output'),timeout=timed_out)
                if args[0]=='inspect':return response(output=json.dumps({'ExitCode':exit_code,'Running':False,'OOMKilled':False}))
                if args[0]=='rm':return response(code=cleanup)
                self.fail(str(args))
            with patch('sandbox_runner.command',execute):
                result=await runner.attempt(BASIC,IMAGE_ID)
            self.assertEqual(calls[-1][:2],['rm','--force'])
            self.assertTrue(calls[-1][-1].startswith('pipelinemedic-sandbox-'))
            return result
        return asyncio.run(check())

    def test_real_exit_status_is_required_and_cleanup_is_confirmed(self):
        result=self.attempt()
        self.assertEqual(result['state'],'passed');self.assertTrue(result['cleanup_confirmed'])
        self.assertEqual(self.attempt(exit_code=12)['state'],'blocked')
        self.assertEqual(self.attempt(summary=False)['state'],'blocked')

    def test_timeout_and_failed_cleanup_never_pass(self):
        self.assertEqual(self.attempt(timed_out=True)['state'],'timeout')
        self.assertEqual(self.attempt(cleanup=1)['state'],'error')

    def test_comparison_requires_reproduced_failure(self):
        async def check():
            runner=DockerSandbox(docker='docker')
            runner.status=AsyncMock(return_value={'ready':True,'image_id':IMAGE_ID})
            runner.attempt=AsyncMock(side_effect=[{'state':'failed'},{'state':'passed'}])
            result=await runner.validate(BASIC,{**BASIC,'requirements.txt':'# patch\n'})
            self.assertEqual(result['state'],'passed')
            runner.attempt=AsyncMock(side_effect=[{'state':'passed'},{'state':'passed'}])
            self.assertEqual((await runner.validate(BASIC,{**BASIC,'requirements.txt':'# patch\n'}))['state'],'not_reproduced')
            with self.assertRaises(SandboxError):await runner.validate(BASIC,{**BASIC,'tests/test_example.py':'changed'})
        asyncio.run(check())

    def test_wheel_folder_rejects_other_files(self):
        with tempfile.TemporaryDirectory(dir=Path(__file__).parent) as directory:
            runner=DockerSandbox(docker='docker');runner.wheels=Path(directory)
            (runner.wheels/'credentials.env').write_text('do not mount')
            with self.assertRaises(SandboxError):runner.wheel_directory(True)


class SandboxApiTests(unittest.TestCase):
    def test_missing_runtime_is_honest_and_preserves_proposal(self):
        with TestClient(application.app) as client, patch('app.DockerSandbox.status',AsyncMock(return_value={'ready':False,'message':'Docker unavailable','policy':{}})):
            run=client.post('/api/runs',json={'mode':'demo'}).json()
            result=client.post('/api/runs/'+run['id']+'/sandbox',json={}).json()
            self.assertEqual(result['sandbox']['state'],'unavailable')
            self.assertEqual(result['sandbox']['selected_paths'],['tests/test_url.py'])
            self.assertEqual(result['status'],'awaiting approval')
            evidence=client.get('/api/runs/'+run['id']+'/evidence').json()
            self.assertEqual(evidence['sandbox']['state'],'unavailable')
            self.assertFalse(result['sandbox']['full_ci_verified'])
            self.assertEqual(client.post('/api/runs/'+run['id']+'/sandbox',json={'files':['../test.py']}).status_code,400)

    def test_workflow_command_sandbox_requests_are_rejected(self):
        with TestClient(application.app) as client:
            run=client.post('/api/runs',json={'mode':'demo','scenario':'npm'}).json()
            self.assertEqual(client.post('/api/runs/'+run['id']+'/sandbox',json={}).status_code,400)

    def test_required_policy_blocks_unvalidated_stale_and_running_proposals(self):
        with TestClient(application.app) as client, patch.dict(os.environ,{'PIPELINEMEDIC_REQUIRE_SANDBOX':'1'}), patch('app.Produck') as transport:
            run=client.post('/api/runs',json={'mode':'demo'}).json()
            application.runs[run['id']]['mode']='live'
            for checked in ({},{'state':'passed','patch_digest':'wrong'},{'state':'running'}):
                application.runs[run['id']]['sandbox']=checked
                self.assertEqual(client.post('/api/runs/'+run['id']+'/repair',json={'approved':True}).status_code,409)
            transport.assert_not_called()

    def test_failed_optional_comparison_also_blocks_publication(self):
        with TestClient(application.app) as client, patch.dict(os.environ,{'PIPELINEMEDIC_REQUIRE_SANDBOX':'0'}), patch('app.Produck') as transport:
            run=client.post('/api/runs',json={'mode':'demo'}).json()
            application.runs[run['id']]['mode']='live'
            for state in ('failed','timeout','blocked','not_reproduced','error','interrupted'):
                application.runs[run['id']]['sandbox']={'state':state}
                self.assertEqual(client.post('/api/runs/'+run['id']+'/repair',json={'approved':True}).status_code,409)
            transport.assert_not_called()

    def test_restart_never_restores_a_running_sandbox_as_passed(self):
        store=RunStore(':memory:')
        store.save({'id':'x','status':'awaiting approval','created':1,'sandbox':{'state':'running'}})
        self.assertEqual(store.load()['x']['sandbox']['state'],'interrupted')
        store.close()
