"""Regression tests for the Produck route-binding failure. Everything here is mocked."""
import asyncio
import json
import unittest
from unittest.mock import AsyncMock, patch

import httpx

from app import Produck, RouteNotConnected, RouterError, diagnose, redact
from github_flow import GitHubFlow
from produck_apps import AppToolError, ProduckAppTools

DENIED = {"jsonrpc": "2.0", "id": 1, "error": {"code": -32000, "message": "access denied, not authenticated"}}


def rpc_with(*responses):
    """Run one tools/call against scripted HTTP responses; return (outcome, request count, sleeps)."""
    async def go():
        with patch.dict("os.environ", {"PRODUCK_API_KEY": "test-only"}):
            router = Produck()
        await router.http.aclose()
        queue, seen = list(responses), []

        def handler(request):
            seen.append(json.loads(request.content))
            return queue.pop(0)
        router.http = httpx.AsyncClient(transport=httpx.MockTransport(handler))
        with patch("app.asyncio.sleep", new_callable=AsyncMock) as sleep:
            try:
                outcome = await router.rpc("tools/call", {}, retry=True)
            except RouterError as exc:
                outcome = exc
        await router.http.aclose()
        return outcome, len(seen), [c.args[0] for c in sleep.call_args_list]
    return asyncio.run(go())


class ErrorLayerTests(unittest.TestCase):
    def test_route_binding_401_is_not_reported_as_a_bad_key(self):
        outcome, _, _ = rpc_with(httpx.Response(401, json=DENIED))
        self.assertIsInstance(outcome, RouteNotConnected)
        self.assertIn("access denied, not authenticated", str(outcome))
        self.assertNotIn("API key was rejected", str(outcome))

    def test_rejected_key_is_reported_as_such(self):
        outcome, _, _ = rpc_with(httpx.Response(401, json={"error": "unauthorized"}))
        self.assertNotIsInstance(outcome, RouteNotConnected)
        self.assertIn("API key was rejected", str(outcome))

    def test_rate_limit_waits_as_long_as_produck_asks(self):
        ok = httpx.Response(200, json={"jsonrpc": "2.0", "id": 1, "result": {"ok": True}})
        outcome, count, sleeps = rpc_with(httpx.Response(429, json={"error": "rate_limited", "retry_after_seconds": 7}), ok)
        self.assertEqual((outcome, count, sleeps), ({"ok": True}, 2, [7]))

    def test_redaction_covers_json_and_github_tokens(self):
        text = redact('{"token":"abc123","x":1} ghp_' + "a" * 36)
        self.assertNotIn("abc123", text)
        self.assertNotIn("ghp_a", text)
        self.assertIn('"x":1', text)


def flow_with(statuses, apps=None):
    router = type("Router", (), {})()
    router.call = AsyncMock(return_value={"status": 200, "body": {"from": "hosted"}})
    flow = GitHubFlow(router, lambda x: x, RuntimeError, apps)
    flow.auth = statuses
    return flow


def fake_apps(*results, available=True):
    apps = type("Apps", (), {})()
    apps.available = available
    apps.run = AsyncMock(side_effect=list(results))
    return apps


class RoutingTests(unittest.TestCase):
    def test_ready_route_uses_hosted_execute(self):
        apps = fake_apps()
        flow = flow_with({"commit": "ready"}, apps)
        commit={"sha":"a"*40,"commit":{"message":"test commit"}}
        flow.router.call.return_value={"status":200,"body":{"commits":[commit]}}
        self.assertEqual(asyncio.run(flow.call("commit", {"ref": "x"})), {"sha":"a"*40,"message":"test commit","parents":[]})
        apps.run.assert_not_awaited()

    def test_unbound_route_uses_app_tools_not_a_doomed_hosted_call(self):
        apps = fake_apps({"jobs": []})
        flow = flow_with({"jobs": "connect_required"}, apps)
        result = asyncio.run(flow.call("jobs", {"owner": "o", "repo": "r", "run_id": 5}))
        self.assertEqual(result, {"jobs": []})
        apps.run.assert_awaited_once_with("GITHUB_LIST_JOBS_FOR_A_WORKFLOW_RUN", {"owner": "o", "repo": "r", "run_id": 5})
        flow.router.call.assert_not_awaited()

    def test_unbound_route_without_app_tools_names_the_real_cause(self):
        flow = flow_with({"jobs": "connect_required"}, fake_apps(available=False))
        with self.assertRaisesRegex(RuntimeError, "actions/runs/\\{run_id\\}/jobs as connect_required"):
            asyncio.run(flow.call("jobs", {}))

    def test_app_tool_payloads_are_normalised_to_github_shapes(self):
        apps = fake_apps({"content": {"sha": "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391", "encoding": "base64", "content": ""}}, {"details": "log text"})
        flow = flow_with({"file": "connect_required", "logs": "connect_required"}, apps)
        self.assertEqual(asyncio.run(flow.call("file", {"path": "requirements.txt"}))["sha"], "e69de29bb2d1d6434b8b29ae775ad8c2e48c5391")
        self.assertEqual(asyncio.run(flow.call("logs", {"job_id": 1})), "log text")

    def test_write_is_refused_when_repair_branch_is_not_confirmed(self):
        """The app tool silently writes to the default branch when the branch is missing."""
        for probe in (AppToolError("404 Not Found"), {"content": {"sha": "other"}}):
            apps = fake_apps(probe)
            flow = flow_with({"write": "connect_required"}, apps)
            with self.assertRaises((RuntimeError, AppToolError)):
                asyncio.run(flow.call("write", {"owner": "o", "repo": "r", "path": "requirements.txt"},
                                      {"message": "m", "content": "eA==", "sha": "old", "branch": "pipelinemedic/x"}))
            self.assertEqual([c.args[0] for c in apps.run.call_args_list], ["GITHUB_GET_REPOSITORY_CONTENT"])
            self.assertEqual(apps.run.call_args_list[0].args[1]["ref"], "pipelinemedic/x")

    def test_discovery_records_auth_status_per_route(self):
        flow = flow_with({})
        from github_flow import ROUTES
        flow.router.call = AsyncMock(return_value=[{"routeId": ROUTES["jobs"], "auth_status": "connect_required"},
                                                   {"routeId": ROUTES["osv"], "auth_status": "public"}])
        asyncio.run(flow.discover())
        self.assertEqual(flow.auth, {"jobs": "connect_required", "osv": "public"})


class AppToolResultTests(unittest.TestCase):
    def run_tool(self, result):
        apps = ProduckAppTools()
        apps._rpc = AsyncMock(return_value=result)
        apps._start = AsyncMock()
        return asyncio.run(apps.run("GITHUB_X", {}))

    def test_success_needs_the_ran_receipt(self):
        ok = {"content": [{"type": "text", "text": "Produck ran GITHUB_X of github on the person's connected account."},
                          {"type": "text", "text": '{"a":1}'}]}
        self.assertEqual(self.run_tool(ok), {"a": 1})

    def test_provider_error_without_iserror_flag_is_a_failure(self):
        with self.assertRaisesRegex(AppToolError, "404"):
            self.run_tool({"content": [{"type": "text", "text": "404 Not Found: no such path"}]})
        with self.assertRaisesRegex(AppToolError, "Not Found"):
            self.run_tool({"content": [{"type": "text", "text": '{"message":"Not Found","status":"404"}'}]})

    def test_stopped_produck_service_says_how_to_start_it(self):
        with self.assertRaisesRegex(AppToolError, "produck daemon"):
            self.run_tool({"isError": True, "content": [{"type": "text", "text":
                "Daemon fetch failed: POST http://127.0.0.1:7457/connections/run (code=ECONNREFUSED; timeout=no)"}]})

    def test_truncated_result_is_a_failure(self):
        with self.assertRaisesRegex(AppToolError, "50,000"):
            self.run_tool({"content": [{"type": "text", "text": "Produck ran GITHUB_X of github."},
                                       {"type": "text", "text": '{"details":"cut of'}]})


class RepairEvidenceTests(unittest.TestCase):
    def test_added_dependency_is_pinned_and_reported_for_osv(self):
        result = diagnose("ModuleNotFoundError: No module named 'httpx'", "requirements.txt", "idna==3.10\n")
        self.assertRegex(result["patched"], r"(?m)^httpx==\d")
        self.assertEqual(result["added"]["name"], "httpx")
        self.assertIn("httpx==" + result["added"]["version"], result["patched"])

    def test_scope_check_rejects_extra_files(self):
        run = {"repo": "o/r", "file_path": "requirements.txt", "github_evidence": {"head_sha": "a"},
               "pull_request": {"commit": "b"}}
        flow = flow_with({})
        flow.call = AsyncMock(return_value={"files": [{"filename": "requirements.txt"}], "total_commits": 1})
        self.assertEqual(asyncio.run(flow.changed_files(run)), ["requirements.txt"])
        flow.call = AsyncMock(return_value={"files": [{"filename": "requirements.txt"}, {"filename": "tests/t.py"}]})
        with self.assertRaisesRegex(RuntimeError, "tests/t.py"):
            asyncio.run(flow.changed_files(run))

    def test_ci_result_requires_the_failed_workflow_to_pass(self):
        run = {"repo": "o/r", "github_evidence": {"workflow": "Demo CI"}, "pull_request": {"commit": "b"}}

        def verdict(*runs):
            flow = flow_with({})
            flow.call = AsyncMock(return_value={"workflow_runs": [
                {"head_sha": "b", "name": n, "status": s, "conclusion": c, "html_url": "u", "id": 1, "event": "push"} for n, s, c in runs]})
            return asyncio.run(flow.ci_result(run))["state"]
        self.assertEqual(verdict(), "pending")
        self.assertEqual(verdict(("Demo CI", "in_progress", None)), "pending")
        self.assertEqual(verdict(("Other", "completed", "success")), "pending")
        self.assertEqual(verdict(("Demo CI", "completed", "success")), "passed")
        self.assertEqual(verdict(("Demo CI", "completed", "success"), ("Other", "completed", "failure")), "failed")


if __name__ == "__main__":
    unittest.main()
