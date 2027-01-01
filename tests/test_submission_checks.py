"""Safety checks for observed Produck envelopes and the judge demo. No external calls."""
import asyncio
import unittest
from unittest.mock import AsyncMock

import app
from tests.support import TestClient
from tests.test_transport_evidence import FIX, HEAD, blob, hosted
from tests.test_produck_routing import fake_apps
from app import RouterError


class LiveEvidenceTests(unittest.TestCase):
    def test_changed_source_stops_before_writes_and_explains_why(self):
        from tests.test_transport_evidence import a_run, scripted, PATCHED
        for content, state in [(PATCHED, "patch already applied"), ("other\n", "source changed")]:
            run = dict(a_run(), trace=[], statuses=app.new_statuses())
            flow = scripted({"file": [blob(content)]})
            with self.assertRaises(RouterError) as caught:
                asyncio.run(flow.publish(run))
            app.record_source_change(run, caught.exception)
            self.assertEqual(run["status"], state)
            self.assertFalse(run["diagnosis"]["eligible"])
            self.assertEqual([c[0] for c in flow.seen], ["file"])

    def test_nested_hosted_file_checks_inner_sha(self):
        good = blob("idna==3.22\n")
        for payload in (good, {"content": good, "encoding": None, "sha": None}):
            flow = hosted({"status": 200, "body": payload})
            self.assertEqual(asyncio.run(flow.call("file")), good)
        bad = {"content": {**good, "sha": HEAD}}
        with self.assertRaisesRegex(RouterError, "SHA"):
            asyncio.run(hosted({"status": 200, "body": bad}).call("file"))

    def test_fallback_requires_matching_account_and_records_both_attempts(self):
        for matched in (False, True):
            flow = hosted({"status": 200, "body": {"content": None}})
            flow.apps = fake_apps({"content": blob("safe")})
            flow.account_matched = matched
            events = []
            flow.on_event = events.append
            if matched:
                result = asyncio.run(flow.call("file", {"path": "a"}, query={"ref": HEAD}))
                self.assertEqual(result, blob("safe"))
                self.assertEqual(flow.apps.run.await_args.args[1]["ref"], HEAD)
                self.assertEqual([(e["transport"], e["outcome"]) for e in events],
                                 [("hosted", "failed"), ("app", "ok")])
            else:
                with self.assertRaises(RouterError):
                    asyncio.run(flow.call("file"))
                flow.apps.run.assert_not_awaited()

    def test_incomplete_fallback_never_becomes_evidence(self):
        flow = hosted({"status": 200, "body": None})
        flow.apps = fake_apps({"content": {**blob("abc"), "content": "!!"}})
        flow.account_matched = True
        with self.assertRaisesRegex(RouterError, "base64"):
            asyncio.run(flow.call("file"))

    def test_incomplete_advisory_data_is_not_a_clean_scan(self):
        for payload in [None, {"error":"bad"}, {"vulns":None}, {"vulns":[{}]}]:
            with self.assertRaises(RouterError):
                asyncio.run(hosted({"status":200,"body":payload}).advisories("httpx","0.29.0"))

    def test_other_commit_or_unknown_workflow_never_passes(self):
        run = {"repo":"o/r", "pull_request":{"commit":FIX}, "github_evidence":{}}
        row = {"head_sha":FIX, "name":"CI", "status":"completed", "conclusion":"success"}
        flow = hosted()
        flow.call = AsyncMock(return_value={"workflow_runs":[row]})
        self.assertEqual(asyncio.run(flow.ci_result(run))["state"], "pending")
        run["github_evidence"]["workflow"] = "CI"
        row["head_sha"] = HEAD
        with self.assertRaisesRegex(RouterError, "SHA"):
            asyncio.run(flow.ci_result(run))


class DemoTests(unittest.TestCase):
    def test_default_demo_matches_offline_wheels_and_evidence_omits_test_output(self):
        with TestClient(app.app) as client:
            run = client.post("/api/runs", json={"mode":"demo"}).json()
            self.assertEqual(run["diagnosis"]["patched"], "idna==3.22\nhttpx==0.29.0\n")
            saved = app.runs[run["id"]]
            saved["sandbox"] = {"baseline":{"log":"private1", "state":"failed"},
                                "patched":{"log":"private2", "state":"passed"}}
            evidence = client.get("/api/runs/"+run["id"]+"/evidence").json()
            self.assertNotIn("private", str(evidence))
            self.assertEqual(evidence["sandbox"]["patched"]["state"], "passed")
            self.assertIn("log", saved["sandbox"]["patched"])

    def test_caller_cannot_replace_reviewed_operations(self):
        with TestClient(app.app) as client:
            self.assertEqual(client.post("/api/runs", json={"mode":"live","logs_code":"other"}).status_code, 400)
            run = client.post("/api/runs", json={"mode":"demo"}).json()
            app.runs[run["id"]]["mode"] = "live"
            url = "/api/runs/"+run["id"]+"/repair"
            result = client.post(url, json={"approved":True,"code":"other"})
            self.assertEqual(result.status_code, 400)
            self.assertIn("disabled", result.json()["detail"])
