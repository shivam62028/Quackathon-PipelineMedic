"""Multi-format inspection and bounded repair regressions. No repository code is executed."""
import asyncio
import configparser
import json
import unittest
import tomllib
from unittest.mock import AsyncMock,patch
from app import app,diagnose,valid_path
from file_support import DEMOS, inspect_file, pinned_dependencies
from github_flow import GitHubFlow
from tests.support import TestClient

MISSING="ModuleNotFoundError: No module named 'httpx'"


class FileSupportTests(unittest.TestCase):
    def test_arbitrary_text_extensions_and_extensionless_paths(self):
        for path in ('src/App.vue','src/page.svelte','infra/main.tf','config/custom.xyz','Gemfile','config/BUILD','.editorconfig'):
            self.assertTrue(valid_path(path),path)
            result=diagnose('Build failed; developer investigation needed',path,'example text\n')
            self.assertFalse(result['eligible'])
            self.assertEqual(result['inspection']['syntax'],'not_checked')

    def test_generic_file_inspection_rejects_binary_and_oversized_content(self):
        for content in ('hello\x00world','abc\x03','x'*100_001):
            with self.assertRaises(ValueError):
                diagnose('failed','config/custom.xyz',content)
        for path in ('cert.pem','private.key','archive.whl','photo.webp'):
            self.assertFalse(valid_path(path),path)

    def test_accepts_multiple_source_and_config_families(self):
        for path in ('run_store.py','src/app.ts','web/App.tsx','src/main.js','package.json','pyproject.toml','setup.cfg','requirements-dev.txt','requirements/dev.in','k8s/deployment.yaml','Dockerfile','docker/Dockerfile.prod','Makefile','scripts/test.sh','src/main.go','src/Main.java','.gitlab-ci.yml','.eslintrc.json'):
            self.assertTrue(valid_path(path),path)

    def test_rejects_traversal_secrets_binaries_and_malformed_paths(self):
        for path in ('../app.py','src/../../app.py','/app.py','C:/app.py','src\\app.py','.git/config','.ssh/id_rsa','.env','.env.example','.npmrc','secrets.yaml','src//app.py','file.zip','module.so','\napp.py','https://github.com/o/r/blob/main/app.py'):
            self.assertFalse(valid_path(path),path)

    def test_inspection_does_not_execute_python_or_invent_a_typescript_parser(self):
        self.assertEqual(inspect_file('run_store.py','raise RuntimeError("must not execute")')['syntax'],'valid')
        result=diagnose('TypeError: broken','src/app.ts','const value = unknownThing();')
        self.assertFalse(result['eligible'])
        self.assertEqual(result['inspection']['syntax'],'not_checked')

    def test_jsonc_configs_are_not_falsely_treated_as_invalid_strict_json(self):
        for path in ('tsconfig.json','tsconfig.build.json','jsconfig.json','settings.jsonc'):
            result=diagnose(path+' JSON parse error',path,'{// comment\n"value":true,}\n')
            self.assertFalse(result['eligible'])
            self.assertEqual(result['inspection']['syntax'],'not_checked')

    def test_missing_path_explains_failed_commit_instead_of_falling_back_to_main(self):
        async def check():
            flow=GitHubFlow(None,None,RuntimeError)
            flow.discovery={'ready':True}
            flow._pages=AsyncMock(return_value=[{'conclusion':'failure','id':1,'head_sha':'a'*40}])
            flow.call=AsyncMock(side_effect=['SyntaxError: failure',RuntimeError('Provider HTTP 404')])
            with self.assertRaisesRegex(RuntimeError,'failed commit') as caught:
                await flow.investigate('o/r','1','run_store.py')
            self.assertEqual(caught.exception.stage,'evidence')
            self.assertEqual(flow.call.call_args.kwargs['query'],{'ref':'a'*40})
        asyncio.run(check())

    def test_source_missing_import_suggests_dependency_files(self):
        result=diagnose(MISSING,'run_store.py','import httpx\n')
        self.assertFalse(result['eligible'])
        self.assertIn('pyproject.toml',result['suggested_targets'])
        self.assertEqual(result['patched'],'import httpx\n')

    def test_requirement_variants_are_idempotent_and_includes_need_review(self):
        for path in ('requirements-dev.txt','requirements.in','requirements/dev.txt'):
            result=diagnose(MISSING,path,'idna==3.22\n')
            self.assertTrue(result['eligible'],path)
            self.assertFalse(diagnose(MISSING,path,result['patched'])['eligible'])
        self.assertFalse(diagnose(MISSING,'requirements.txt','-r base.txt\n')['eligible'])
        self.assertFalse(diagnose(MISSING,'requirements.txt','HTTPX[http2]>=0.28\n')['eligible'])

    def test_pyproject_preserves_other_metadata_comments_and_quoted_brackets(self):
        source='[project]\nname="sample"\ndependencies = [\n "idna==3.22", # keep this comment\n "pkg[extra]>=1",\n]\n[tool.sample]\nflag=true\n'
        result=diagnose(MISSING,'pyproject.toml',source)
        self.assertTrue(result['eligible'])
        parsed=tomllib.loads(result['patched'])
        self.assertEqual(parsed['project']['dependencies'],['idna==3.22','pkg[extra]>=1','httpx==0.29.0'])
        self.assertIn('# keep this comment',result['patched'])
        self.assertTrue(parsed['tool']['sample']['flag'])
        self.assertFalse(diagnose(MISSING,'pyproject.toml',result['patched'])['eligible'])

    def test_pyproject_handles_single_line_empty_and_absent_dependencies(self):
        for assignment in ('dependencies=[]\n','dependencies=["idna==3.22"]\n',''):
            source='[project]\nname="sample"\n'+assignment
            result=diagnose(MISSING,'pyproject.toml',source)
            self.assertTrue(result['eligible'],assignment)
            self.assertIn('httpx==0.29.0',tomllib.loads(result['patched'])['project']['dependencies'])

    def test_dynamic_and_complex_dependency_layouts_are_not_rewritten(self):
        for source in ('[project]\ndynamic=["dependencies"]\n','[tool.poetry.dependencies]\npython="^3.11"\n','[project]\ndependencies=["httpx>=0.28"]\n','[project]\ndynamic=123\n'):
            self.assertFalse(diagnose(MISSING,'pyproject.toml',source)['eligible'])

    def test_setup_cfg_preserves_metadata_and_adds_one_dependency(self):
        source='[metadata]\nname = sample\n[options]\ninstall_requires =\n    idna==3.22\n\n[options.extras_require]\ndev = pytest\n'
        result=diagnose(MISSING,'setup.cfg',source)
        self.assertTrue(result['eligible'])
        config=configparser.ConfigParser();config.read_string(result['patched'])
        self.assertEqual(config['metadata']['name'],'sample')
        self.assertEqual(config['options.extras_require']['dev'],'pytest')
        self.assertIn('httpx==0.29.0',config['options']['install_requires'])
        self.assertFalse(diagnose(MISSING,'setup.cfg',result['patched'])['eligible'])

    def test_json_repair_preserves_string_values_and_requires_named_ci_error(self):
        source='{"name":"a,}","values":[1,2,],"escaped":"\\\"hello",}\n'
        result=diagnose('EJSONPARSE package.json: Unexpected token }','package.json',source)
        self.assertTrue(result['eligible'])
        self.assertEqual(json.loads(result['patched']),{'name':'a,}','values':[1,2],'escaped':'"hello'})
        self.assertFalse(diagnose('EJSONPARSE other.json','package.json',source)['eligible'])
        self.assertFalse(diagnose('package.json EJSONPARSE','package.json','{"a":1,"a":2,}')['eligible'])

    def test_json_missing_values_are_not_mislabelled_as_trailing_commas(self):
        for source in ('[,]', '{,}', '{"a":,}', '[1,,]'):
            self.assertFalse(diagnose('package.json EJSONPARSE','package.json',source)['eligible'],source)

    def test_tests_and_generated_locks_are_inspection_only(self):
        for path in ('package-lock.json','tests/fixture.json'):
            result=diagnose(path+' JSONDecodeError',path,'{"value":1,}')
            self.assertFalse(result['eligible'])
            self.assertTrue(result['inspection']['protected'])
        self.assertFalse(diagnose("tests/test_app.py SyntaxError: Missing parentheses in call to 'print'",'tests/test_app.py','print "hello"\n')['eligible'])

    def test_literal_python_print_repair_parses_but_complex_expressions_need_review(self):
        logs="src/app.py SyntaxError: Missing parentheses in call to 'print'"
        result=diagnose(logs,'src/app.py','print "hello"\n')
        self.assertEqual(result['patched'],'print("hello")\n')
        self.assertEqual(result['patched_inspection']['syntax'],'valid')
        self.assertFalse(diagnose(logs,'src/app.py','print some_function()\n')['eligible'])
        self.assertFalse(diagnose(logs,'src/app.py',result['patched'])['eligible'])

    def test_command_repairs_preserve_format_and_skip_heredocs_defines_and_continuations(self):
        logs='npm error Unknown command: build'
        for path,source in [('Dockerfile','FROM node:22-slim\nRUN npm build\n'),('Makefile','build:\n\tnpm build\n'),('scripts/build.sh','#!/bin/sh\nnpm build\n')]:
            result=diagnose(logs,path,source)
            self.assertTrue(result['eligible'],path)
            self.assertIn('npm run build',result['patched'])
            self.assertFalse(diagnose(logs,path,result['patched'])['eligible'])
        for path,source in [('Dockerfile','RUN <<EOF\nRUN npm build\nEOF\n'),('Makefile','define SOMETHING\n\tnpm build\nendef\n'),('scripts/build.sh','cat <<EOF\nnpm build\nEOF\n')]:
            self.assertFalse(diagnose(logs,path,source)['eligible'],path)
        self.assertFalse(diagnose(logs,'k8s/deployment.yml','run: npm build\n')['eligible'])

    def test_missing_build_script_is_not_fixed_by_renaming_the_command(self):
        result=diagnose('npm error Missing script: build','.github/workflows/ci.yml','steps:\n  - run: npm build\n')
        self.assertFalse(result['eligible'])

    def test_pins_only_come_from_python_dependency_manifests(self):
        self.assertEqual(pinned_dependencies('src/app.py','httpx==0.29.0'),[])
        self.assertEqual(pinned_dependencies('package.json','"httpx==0.29.0"'),[])
        self.assertEqual(pinned_dependencies('pyproject.toml','[project]\ndependencies=["idna==3.22"]'),[('idna','3.22')])

    def test_every_demo_reaches_the_expected_safe_outcome(self):
        with TestClient(app) as client:
            catalog=client.get('/api/file-support').json()
            self.assertIn('.ts',catalog['inspection_suffixes'])
            self.assertNotIn('source',catalog['demos']['python'])
            for key,item in DEMOS.items():
                result=client.post('/api/runs',json={'mode':'demo','scenario':key}).json()
                self.assertEqual(result['file_path'],item['path'])
                self.assertEqual(result['status'],'needs developer' if key=='typescript' else 'awaiting approval',key)
                self.assertNotIn('provider_calls',result)
                if result['diagnosis']['eligible']:
                    self.assertFalse(diagnose(item['logs'],item['path'],result['diagnosis']['patched'])['eligible'],key)
                    self.assertTrue(result['review']['evidence'],key)
