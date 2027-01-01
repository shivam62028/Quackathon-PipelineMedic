"""Regression tests for transport lookup, truncated evidence, ambiguous writes and statuses. All mocked."""
import asyncio
import base64
import hashlib
import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import AsyncMock, patch

import httpx
from tests.support import TestClient

import app as application
from app import Produck, RouteNotConnected, RouterError
from github_flow import ROUTES, GitHubFlow
from produck_apps import AppResultCut, AppServiceDown, AppToolError, ProduckAppTools, find_command

HEAD, FIX = "a" * 40, "b" * 40
PATCHED = "idna==3.22\nhttpx==0.29.0\n"


def blob(text):
    data = text.encode()
    return {"sha": hashlib.sha1(b"blob %d\0" % len(data) + data).hexdigest(), "encoding": "base64",
            "size": len(data), "content": base64.b64encode(data).decode()}


def hosted(*replies):
    """A flow whose hosted execute returns scripted provider envelopes."""
    router = type("Router", (), {})()
    router.call = AsyncMock(side_effect=list(replies))
    return GitHubFlow(router, lambda x: x, RouterError)


def scripted(answers):
    """A flow whose call() is answered per kind; each value is a list consumed in order."""
    flow = GitHubFlow(None, None, RouterError)
    flow.seen = []

    async def call(kind, params=None, body=None, query=None):
        flow.seen.append((kind, params, body, query))
        answer = answers[kind].pop(0)
        if isinstance(answer, Exception): raise answer
        return answer
    flow.call = call
    return flow


def lost(message="timed out"):
    exc = RouterError(message)
    exc.ambiguous = True
    return exc


def a_run():
    return {"id": "abc", "repo": "o/r", "file_path": "requirements.txt",
            "github_evidence": {"sha": blob("idna==3.22\n")["sha"], "head_sha": HEAD, "head_branch": "demo", "workflow": "CI"},
            "diagnosis": {"category": "dependency", "patched": PATCHED, "reason": "missing import"}}


class CommandLookupTests(unittest.TestCase):
    def test_installed_command_is_found_when_path_lacks_it(self):
        """A backend started from an older shell has no .produck/bin on PATH."""
        with tempfile.TemporaryDirectory() as home:
            name = "produck.cmd" if os.name == "nt" else "produck"
            target = Path(home) / "bin" / name
            target.parent.mkdir()
            target.write_text("")
            target.chmod(0o755)
            with patch.dict(os.environ, {"PATH": "", "PRODUCK_HOME": home}):
                self.assertEqual(Path(find_command()), target)

    def test_missing_installation_is_unavailable_with_a_reason(self):
        with tempfile.TemporaryDirectory() as home, patch.dict(os.environ, {"PATH": "", "PRODUCK_HOME": home}):
            apps = ProduckAppTools()
        self.assertFalse(apps.available)
        self.assertIn("not installed", apps.problem)


FAKE_SERVER = r'''
import json, sys
mode = sys.argv[1]
for line in sys.stdin:
    m = json.loads(line)
    if "id" not in m: continue
    name = m.get("params", {}).get("name")
    if m["method"] == "initialize": result = {}
    elif mode == "down": result = {"isError": True, "content": [{"type": "text", "text": "Daemon fetch failed: POST http://127.0.0.1:7457/x (code=ECONNREFUSED; timeout=no)"}]}
    elif name == "produck_list_connections":
        state = "needs_sign_in" if mode == "signin" else "connected"
        result = {"content": [{"type": "text", "text": json.dumps({"connections": [{"app": "github", "account": "octo", "state": state}]})}]}
    elif mode == "crash": sys.exit(1)
    elif mode == "cut": result = {"content": [{"type": "text", "text": "Produck ran T of github."}, {"type": "text", "text": '{"a":"b\n[Produck cut this result at 50,000 characters.]'}]}
    else: result = {"content": [{"type": "text", "text": "Produck ran T of github."}, {"type": "text", "text": '{"a":1}'}]}
    print(json.dumps({"jsonrpc": "2.0", "id": m["id"], "result": result}), flush=True)
'''


class LocalServerTests(unittest.TestCase):
    """Runs the real stdio client against a stand-in server process."""
    def use(self, mode, action):
        async def go():
            with tempfile.TemporaryDirectory() as folder:
                script = Path(folder) / "server.py"
                script.write_text(FAKE_SERVER)
                async with ProduckAppTools([sys.executable, str(script), mode]) as apps:
                    await apps.check()
                    return apps, (await action(apps) if action else None)
        return asyncio.run(go())

    def test_round_trip_and_connected_account(self):
        apps, result = self.use("ok", lambda a: a.run("T", {}))
        self.assertEqual((result, apps.account, apps.available), ({"a": 1}, "octo", True))

    def test_stopped_service_makes_app_tools_unavailable(self):
        apps, _ = self.use("down", None)
        self.assertFalse(apps.available)
        self.assertIn("produck daemon", apps.problem)

    def test_account_needing_sign_in_is_unavailable(self):
        apps, _ = self.use("signin", None)
        self.assertFalse(apps.available)
        self.assertIn("sign", apps.problem)

    def test_lost_connection_during_a_call_is_an_unknown_outcome(self):
        with self.assertRaises(AppToolError) as caught:
            self.use("crash", lambda a: a.run("T", {}))
        self.assertTrue(caught.exception.ambiguous)

    def test_cut_result_is_truncated_evidence(self):
        with self.assertRaises(AppResultCut) as caught:
            self.use("cut", lambda a: a.run("T", {}))
        self.assertEqual(caught.exception.stage, "evidence")


class HostedTransportTests(unittest.TestCase):
    def rpc(self, handler, retry=False):
        async def go():
            with patch.dict(os.environ, {"PRODUCK_API_KEY": "test-only"}):
                router = Produck()
            await router.http.aclose()
            router.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
            try:
                with patch("app.asyncio.sleep", new_callable=AsyncMock):
                    return await router.rpc("tools/call", {}, retry=retry)
            finally:
                await router.http.aclose()
        return asyncio.run(go())

    def test_unbound_route_401_is_an_authorization_failure_not_authentication(self):
        body = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": "access denied, not authenticated"}}
        with self.assertRaises(RouteNotConnected) as caught:
            self.rpc(lambda r: httpx.Response(401, json=body))
        self.assertEqual((caught.exception.stage, caught.exception.ambiguous), ("authorization", False))
        with self.assertRaises(RouterError) as caught:
            self.rpc(lambda r: httpx.Response(401, json={"error": "unauthorized"}))
        self.assertEqual(caught.exception.stage, "auth")

    def test_lost_response_is_ambiguous_but_failed_connect_is_not(self):
        for error, ambiguous in ((httpx.ReadTimeout("x"), True), (httpx.RemoteProtocolError("x"), True),
                                 (httpx.ConnectError("x"), False), (httpx.ConnectTimeout("x"), False)):
            def handler(request):
                raise error
            with self.subTest(type(error).__name__), self.assertRaises(RouterError) as caught:
                self.rpc(handler)
            self.assertEqual(caught.exception.ambiguous, ambiguous)


class EvidenceTests(unittest.TestCase):
    def test_truncated_response_is_refused(self):
        flow = hosted({"status": 200, "body_truncated": True, "body": None})
        with self.assertRaises(RouterError) as caught:
            asyncio.run(flow.call("commit", {"ref": HEAD}))
        self.assertEqual(caught.exception.stage, "evidence")

    def test_commit_read_limits_the_page_and_projects_inside_execute(self):
        flow = hosted({"status": 200, "body_truncated": False, "body": {"commits": [{"sha": HEAD, "commit": {"message": "m"}, "parents": []}]}})
        result = asyncio.run(flow.commit_summary("o/r", HEAD))
        code = flow.router.call.call_args.args[1]
        self.assertEqual(result["sha"], HEAD)
        self.assertIn('"per_page": 1', code)
        self.assertIn("body_truncated", code)
        self.assertNotIn("return r;", code)

    def test_commit_sha_must_match_the_requested_commit(self):
        flow = hosted({"status": 200, "body": {"commits": [{"sha": FIX, "commit": {"message": "m"}, "parents": []}]}})
        with self.assertRaisesRegex(RouterError, "different commit"):
            asyncio.run(flow.commit_summary("o/r", HEAD))

    def test_anything_but_one_whole_commit_is_refused(self):
        row = {"sha": HEAD, "commit": {"message": "m"}, "parents": []}
        for body in ({"commits": []}, {"commits": [row, row]}, {"commits": [{**row, "sha": "abc"}]}, {}, None, []):
            with self.subTest(body), self.assertRaises(RouterError) as caught:
                asyncio.run(hosted({"status": 200, "body": body}).commit_summary("o/r", "main"))
            self.assertEqual(caught.exception.stage, "evidence")

    def test_file_contents_must_match_their_git_sha(self):
        good = blob(PATCHED)
        flow = hosted({"status": 200, "body": good}, {"status": 200, "body": {**good, "content": good["content"][:-8]}},
                      {"status": 200, "body": {**good, "encoding": "none", "content": ""}})
        self.assertEqual(asyncio.run(flow.call("file", {}))["sha"], good["sha"])
        for _ in range(2):
            with self.assertRaises(RouterError) as caught:
                asyncio.run(flow.call("file", {}))
            self.assertEqual(caught.exception.stage, "evidence")

    def test_write_receipt_without_a_commit_sha_is_ambiguous(self):
        flow = hosted({"status": 200, "body": {"commit": {}}})
        with self.assertRaises(RouterError) as caught:
            asyncio.run(flow.call("write", {}, body={}))
        self.assertTrue(caught.exception.ambiguous)

    def test_osv_partial_page_is_not_a_clean_result(self):
        flow = hosted({"status": 200, "body": {"vulns": [], "next_page_token": "more"}})
        with self.assertRaises(RouterError) as caught:
            asyncio.run(flow.advisories("x", "1"))
        self.assertEqual(caught.exception.stage, "evidence")

    def test_provider_status_decides_the_stage(self):
        for status, stage in ((401, "authorization"), (403, "authorization"), (404, "execution"), (502, "execution")):
            flow = hosted({"status": status, "body": None, "message": "why"})
            with self.subTest(status), self.assertRaisesRegex(RouterError, f"{status}.*why") as caught:
                asyncio.run(flow.call("commit", {}))
            self.assertEqual(caught.exception.stage, stage)

    def test_log_redirect_is_not_log_text(self):
        flow = hosted({"status": 302, "body": None})
        with self.assertRaisesRegex(RouterError, "redirect"):
            asyncio.run(flow.call("logs", {"job_id": 1}))

    def test_ci_runs_are_read_in_small_pages_until_complete(self):
        def run(i, conclusion="success"):
            return {"id": i, "head_sha": FIX, "name": "CI", "event": "push", "status": "completed", "conclusion": conclusion, "html_url": "u"}
        flow = scripted({"runs": [{"total_count": 3, "workflow_runs": [run(1), run(2)]},
                                  {"total_count": 3, "workflow_runs": [run(3, "failure")]}]})
        result = asyncio.run(flow.ci_result({**a_run(), "pull_request": {"commit": FIX}}))
        self.assertEqual((result["state"], len(result["runs"])), ("failed", 3))
        self.assertEqual([c[3]["page"] for c in flow.seen], [1, 2])
        self.assertLessEqual(flow.seen[0][3]["per_page"], 3)

    def test_missing_page_is_incomplete_evidence(self):
        flow = scripted({"runs": [{"total_count": 3, "workflow_runs": []}]})
        with self.assertRaises(RouterError) as caught:
            asyncio.run(flow.ci_result({**a_run(), "pull_request": {"commit": FIX}}))
        self.assertEqual(caught.exception.stage, "evidence")

    def test_oversized_page_is_read_again_one_item_at_a_time(self):
        flow = scripted({"runs": [AppResultCut("cut"), {"total_count": 0, "workflow_runs": []}]})
        self.assertEqual(asyncio.run(flow.ci_result({**a_run(), "pull_request": {"commit": FIX}}))["state"], "pending")
        self.assertEqual(flow.seen[1][3]["per_page"], 1)


class WorkspaceFeatureTests(unittest.TestCase):
    """The pickers must also survive Produck's 50,000-character limit (about 14,000 per workflow run)."""
    def test_failed_run_picker_reads_small_pages_up_to_its_limit(self):
        pages = [{"total_count": 40, "workflow_runs": [{"id": 3 * p + i} for i in range(3)]} for p in range(4)]
        flow = scripted({"runs": pages})
        self.assertEqual([r["id"] for r in asyncio.run(flow.failed_runs("o/r"))], list(range(10)))
        self.assertEqual({c[3]["status"] for c in flow.seen}, {"failure"})
        self.assertLessEqual(max(c[3]["per_page"] for c in flow.seen), 3)

    def test_hosted_projections_keep_the_fields_the_pickers_show(self):
        flow = hosted({"status": 200, "body": [{"full_name": "o/r", "private": True}]}, {"status": 200, "body": {"workflow_runs": []}})
        self.assertEqual(asyncio.run(flow.repositories()), [{"name": "o/r", "private": True}])
        self.assertIn("full_name:", flow.router.call.call_args.args[1])
        asyncio.run(flow.failed_runs("o/r"))
        for field in ("head_branch:", "head_sha:", "created_at:"):
            self.assertIn(field, flow.router.call.call_args.args[1])

    def test_every_route_has_a_projection(self):
        from github_flow import PROJECT
        self.assertEqual(set(PROJECT), set(ROUTES))

    @unittest.skipUnless(shutil.which("node"), "needs Node.js to run the generated JavaScript")
    def test_repository_projection_accepts_both_shapes_produck_returns(self):
        from github_flow import PROJECT
        repo = {"full_name": "o/r", "private": True, "owner": {}}
        for body in ([repo], {"repositories": [repo]}):
            script = f"const b={json.dumps(body)};console.log(JSON.stringify({PROJECT['repos']}))"
            done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=20)
            self.assertEqual(done.stdout.strip(), '[{"full_name":"o/r","private":true}]', done.stderr[-300:])

    @unittest.skipUnless(shutil.which("node"), "needs Node.js to run the generated JavaScript")
    def test_commit_projection_keeps_parents_and_drops_patches(self):
        from github_flow import PROJECT
        row = {"sha": FIX, "commit": {"message": "m", "tree": {}}, "parents": [{"sha": HEAD, "url": "u"}], "files": [{"patch": "x"}]}
        for body in ([row], {"commits": [row]}):
            script = f"const b={json.dumps(body)};console.log(JSON.stringify({PROJECT['commit']}))"
            done = subprocess.run(["node", "-e", script], capture_output=True, text=True, timeout=20)
            self.assertEqual(json.loads(done.stdout), {"commits": [{"sha": FIX, "commit": {"message": "m"}, "parents": [{"sha": HEAD}]}]})

    def test_repository_listing_is_not_needed_for_a_repair(self):
        from github_flow import REQUIRED
        self.assertNotIn("repos", REQUIRED)


class PublicationTests(unittest.TestCase):
    def test_concurrent_change_stops_before_any_write(self):
        flow = scripted({"file": [blob("changed\n")]})
        with self.assertRaisesRegex(RouterError, "changed") as caught:
            asyncio.run(flow.publish(a_run()))
        self.assertEqual(caught.exception.stage, "publication")
        self.assertEqual([c[0] for c in flow.seen], ["file"])

    def test_lost_write_responses_are_resolved_by_reading_never_by_repeating(self):
        source = blob("idna==3.22\n")
        flow = scripted({"file": [source, blob(PATCHED)], "branch": [lost()], "write": [lost()],
                         "commit": [{"sha": HEAD, "message": "m", "parents": []}, {"sha": FIX, "message": "m", "parents": [HEAD]}], "pr": [lost()],
                         "pulls": [[{"number": 7, "html_url": "https://github.com/o/r/pull/7", "head_sha": FIX}]]})
        result = asyncio.run(flow.publish(a_run()))
        self.assertEqual((result["number"], result["commit"]), (7, FIX))
        for kind in ("branch", "write", "pr"):
            self.assertEqual(sum(c[0] == kind for c in flow.seen), 1)

    def test_unresolved_write_is_reported_as_unknown_and_stops(self):
        source = blob("idna==3.22\n")
        flow = scripted({"file": [source, source], "branch": [{}], "write": [lost()],
                         "commit": [{"sha": HEAD, "message": "m", "parents": []}]})
        with self.assertRaisesRegex(RouterError, "unknown") as caught:
            asyncio.run(flow.publish(a_run()))
        self.assertEqual((caught.exception.stage, caught.exception.ambiguous), ("publication", True))
        self.assertNotIn("pr", [c[0] for c in flow.seen])

    def test_definite_write_failure_is_not_called_ambiguous(self):
        flow = scripted({"file": [blob("idna==3.22\n")], "branch": [RouterError("Provider HTTP 422")]})
        with self.assertRaisesRegex(RouterError, "422") as caught:
            asyncio.run(flow.publish(a_run()))
        self.assertFalse(caught.exception.ambiguous)

    def test_published_commit_must_contain_exactly_the_approved_file(self):
        run = {**a_run(), "pull_request": {"commit": FIX}}
        scope = {"files": [{"filename": "requirements.txt"}], "total_commits": 1, "behind_by": 0}
        good = scripted({"compare": [scope], "file": [blob(PATCHED)]})
        self.assertEqual(asyncio.run(good.confirm_repair(run)), ["requirements.txt"])
        for compare, file in ((scope, blob("other\n")), ({**scope, "total_commits": 2}, blob(PATCHED)),
                              ({**scope, "files": [{"filename": "requirements.txt"}, {"filename": "tests/t.py"}]}, blob(PATCHED))):
            flow = scripted({"compare": [compare], "file": [file]})
            with self.assertRaises(RouterError) as caught:
                asyncio.run(flow.confirm_repair(run))
            self.assertEqual(caught.exception.stage, "publication")


class FakeRouter:
    def __init__(self, statuses=None, enter=None):
        self.tools = {"search": {}, "execute": {}}
        self.enter = enter
        self.statuses = statuses or {}

    async def __aenter__(self):
        if self.enter: raise self.enter
        return self

    async def __aexit__(self, *args): pass

    async def call(self, name, code, retry=False):
        if name == "search":
            return [{"routeId": route, "auth_status": self.statuses.get(kind, "connect_required")} for kind, route in ROUTES.items()]
        if ROUTES["account"] in code: return {"status": 200, "body": {"login": "octo"}}
        if ROUTES["osv"] in code: return {"status": 200, "body": {"vulns": []}}
        return {"status": 200, "body": {"commits": [{"sha": HEAD, "commit": {"message": "m"}, "parents": []}]}}


class FakeApps:
    def __init__(self, problem=None, account="octo"):
        self.problem, self.account = problem, account
        self.available = not problem

    async def __aenter__(self): return self
    async def __aexit__(self, *args): pass
    async def check(self): pass

    async def run(self, tool, args):
        if tool.startswith("GITHUB_LIST_WORKFLOW_RUNS"): return {"total_count": 0, "workflow_runs": []}
        return {"content": blob("idna==3.22\n")}


HOSTED_OK = {"account": "ready", "commit": "ready", "compare": "ready", "pulls": "public", "osv": "public"}


class StatusTests(unittest.TestCase):
    def preflight(self, router, apps):
        with patch("app.Produck", lambda: router), patch("app.ProduckAppTools", lambda: apps), patch("app.tool_data", lambda x: x):
            with TestClient(application.app) as client:
                report = client.post("/api/produck/preflight", json={"repo": "o/r"}).json()
        return report, {s["stage"]: s["state"] for s in report["statuses"]}

    def test_every_stage_is_reported_separately(self):
        report, state = self.preflight(FakeRouter(HOSTED_OK), FakeApps())
        self.assertEqual(state, {"backend": "ok", "auth": "ok", "discovery": "ok", "authorization": "ok", "execution": "ok",
                                 "evidence": "ok", "publication": "not_run", "ci": "not_run"})
        self.assertTrue(report["repair_ready"])

    def test_listing_tools_does_not_imply_github_access(self):
        report, state = self.preflight(FakeRouter(HOSTED_OK), FakeApps(problem="Produck's local service is not running. Start it with `produck daemon`."))
        self.assertEqual((state["auth"], state["discovery"], state["authorization"]), ("ok", "ok", "failed"))
        self.assertFalse(report["repair_ready"])
        detail = next(s["detail"] for s in report["statuses"] if s["stage"] == "authorization")
        self.assertIn("produck daemon", detail)
        self.assertIn("jobs", detail)

    def test_rejected_key_stops_at_authentication(self):
        error = RouterError("The Produck API key was rejected (HTTP 401).")
        error.stage = "auth"
        report, state = self.preflight(FakeRouter(enter=error), FakeApps())
        self.assertEqual((state["backend"], state["auth"], state["discovery"], state["authorization"]), ("ok", "failed", "not_run", "not_run"))
        self.assertFalse(report["repair_ready"])

    def test_different_github_accounts_block_repairs(self):
        report, state = self.preflight(FakeRouter(HOSTED_OK), FakeApps(account="someone-else"))
        self.assertEqual(state["authorization"], "failed")
        self.assertFalse(report["repair_ready"])

    def test_failed_live_run_names_its_stage(self):
        with patch.dict(os.environ, {}, clear=False):
            os.environ.pop("PRODUCK_API_KEY", None)
            with TestClient(application.app) as client:
                run = client.post("/api/runs", json={"mode": "live", "repo": "o/r", "run_id": "5"}).json()
        state = {s["stage"]: s["state"] for s in run["statuses"]}
        self.assertEqual((run["status"], state["auth"], state["publication"]), ("failed", "failed", "not_run"))

    def test_demo_run_claims_no_live_status(self):
        with TestClient(application.app) as client:
            run = client.post("/api/runs", json={"mode": "demo"}).json()
        self.assertNotIn("statuses", run)

    def test_unknown_publication_outcome_is_shown_and_cannot_be_resubmitted(self):
        run = {**a_run(), "id": "unknown1", "run_id": "5", "mode": "live", "status": "awaiting approval", "trace": [],
               "statuses": application.new_statuses()}
        run["diagnosis"].update(eligible=True, diff="d")
        failure = lost("Outcome unknown")
        failure.stage = "publication"
        application.runs["unknown1"] = run
        try:
            with patch("app.Produck", lambda: FakeRouter(HOSTED_OK)), patch("app.ProduckAppTools", lambda: FakeApps()), \
                    patch("app.tool_data", lambda x: x), patch.object(GitHubFlow, "publish", AsyncMock(side_effect=failure)), \
                    TestClient(application.app) as client:
                result = client.post("/api/runs/unknown1/repair", json={"approved": True}).json()
                again = client.post("/api/runs/unknown1/repair", json={"approved": True})
        finally:
            application.runs.pop("unknown1")
        self.assertIn("outcome unknown", result["status"])
        self.assertEqual({s["stage"]: s["state"] for s in result["statuses"]}["publication"], "unknown")
        self.assertEqual(again.status_code, 409)

    def test_status_reports_key_state_without_the_key(self):
        with patch.dict(os.environ, {"PRODUCK_API_KEY": "super-secret-value"}), TestClient(application.app) as client:
            response = client.get("/api/status")
        self.assertTrue(response.json()["key_configured"])
        self.assertFalse(response.json()["restart_needed"])
        self.assertNotIn("super-secret-value", response.text)


if __name__ == "__main__":
    unittest.main()
