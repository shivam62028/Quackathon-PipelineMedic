"""Persistence and review regressions. No external services are contacted."""
import copy
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from fastapi.testclient import TestClient as PersistedClient
import app as application
from run_store import RunStore
from tests.support import TestClient

class RunStoreTests(unittest.TestCase):
    def test_restart_preserves_evidence_and_updates_one_record(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'runs.sqlite3'
            store = RunStore(path)
            run = {'id': 'repair1', 'created': 10, 'status': 'awaiting approval', 'trace': [], 'mode': 'live'}
            store.save(run)
            run['ci'] = {'state': 'passed'}
            store.save(run)
            store.close()
            reopened = RunStore(path)
            self.assertEqual(list(reopened.load()), ['repair1'])
            self.assertEqual(reopened.load()['repair1']['ci']['state'], 'passed')
            reopened.close()

    def test_interrupted_work_is_never_resumed_or_approved(self):
        store = RunStore(':memory:')
        for ident, state in [('write1', 'publishing'), ('read1', 'investigating')]:
            store.save({'id': ident, 'status': state, 'created': 1, 'trace': [], 'mode': 'live', 'diagnosis': {'eligible': True}})
        recovered = store.load()
        self.assertIn('outcome unknown', recovered['write1']['status'])
        self.assertIn('interrupted', recovered['read1']['status'])
        self.assertEqual(len(store.load()['write1']['trace']), 1)
        with patch.object(application, 'runs', recovered), patch.object(application, 'store', store):
            with PersistedClient(application.app) as client:
                self.assertEqual(client.post('/api/runs/write1/repair', json={'approved': True}).status_code, 409)
        store.close()

    def test_http_history_survives_store_reopen(self):
        with tempfile.TemporaryDirectory() as directory:
            path = Path(directory) / 'runs.sqlite3'
            store = RunStore(path)
            with patch.object(application, 'store', store), patch.object(application, 'runs', {}):
                with PersistedClient(application.app) as client:
                    run = client.post('/api/runs', json={'mode': 'demo'}).json()
            store.close()
            store = RunStore(path)
            with patch.object(application, 'store', store), patch.object(application, 'runs', store.load()):
                with PersistedClient(application.app) as client:
                    recovered = client.get('/api/runs/' + run['id']).json()
                    self.assertEqual(recovered['diagnosis']['diff'], run['diagnosis']['diff'])
                    self.assertEqual(client.get('/api/runs').json()[0]['id'], run['id'])
                    self.assertEqual(recovered['status'], 'awaiting approval')
            store.close()

class ReviewTests(unittest.TestCase):
    def test_each_simulation_cites_its_error_without_claiming_live_ci(self):
        with TestClient(application.app) as client:
            for scenario in ('dependency', 'npm', 'pytest'):
                run = client.post('/api/runs', json={'mode': 'demo', 'scenario': scenario}).json()
                review = run['review']
                self.assertEqual(review['source'], 'simulated fixture')
                self.assertEqual(review['scope']['files'], 1)
                self.assertTrue(review['evidence'])
                for cite in review['evidence']:
                    self.assertEqual(cite['text'], run['logs'].splitlines()[cite['line'] - 1])
                self.assertNotIn('ci', run)
                self.assertIsNone(review['dependency'])

    def test_log_citations_redact_secrets_and_preserve_line_numbers(self):
        run = {'id': 'new', 'mode': 'live', 'file_path': 'requirements.txt', 'diagnosis': {'category': 'Missing Python dependency', 'eligible': True}}
        logs = "setup\nModuleNotFoundError: No module named 'fastapi' token=private-value"
        with patch.object(application, 'runs', {}):
            review = application.review_evidence(run, logs)
        self.assertEqual(review['evidence'][0]['line'], 2)
        self.assertNotIn('private-value', review['evidence'][0]['text'])
        self.assertIn('[REDACTED]', review['evidence'][0]['text'])

    def test_related_repairs_exclude_simulations_and_unverified_runs(self):
        run = {'id': 'new', 'mode': 'live', 'file_path': 'requirements.txt', 'diagnosis': {'category': 'Missing Python dependency', 'eligible': True}}
        previous = {**copy.deepcopy(run), 'id': 'previous', 'repo': 'o/r', 'ci': {'state': 'passed'}}
        with patch.object(application, 'runs', {'good': previous, 'demo': {**previous, 'id': 'demo', 'mode': 'demo'}, 'pending': {**previous, 'id': 'pending', 'ci': {'state': 'pending'}}}):
            result = application.review_evidence(run, '')
        self.assertEqual([r['id'] for r in result['related_verified_repairs']], ['previous'])

    def test_unknown_signature_does_not_claim_a_patch(self):
        run = {'id': 'new', 'mode': 'demo', 'file_path': 'requirements.txt', 'diagnosis': {'category': 'Needs investigation', 'eligible': False}}
        self.assertEqual(application.review_evidence(run, 'unknown')['scope']['files'], 0)
