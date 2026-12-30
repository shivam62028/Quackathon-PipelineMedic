import asyncio
import base64
import unittest
from unittest.mock import AsyncMock
from github_flow import GitHubFlow

class FlowTests(unittest.TestCase):
 def test_real_http_failure_is_not_success(self):
  router=type("Router",(),{})(); router.call=AsyncMock(return_value={"status":401,"body":{}})
  flow=GitHubFlow(router,lambda x:x,RuntimeError)
  with self.assertRaisesRegex(RuntimeError,"401"): asyncio.run(flow.call("runs",{"owner":"o","repo":"r"}))
 def test_log_redirect_is_not_treated_as_log_text(self):
  router=type("Router",(),{})(); router.call=AsyncMock(return_value={"status":302,"body":""})
  with self.assertRaisesRegex(RuntimeError,"redirect"): asyncio.run(GitHubFlow(router,lambda x:x,RuntimeError).call("logs"))
 def test_investigation_uses_commit_and_two_services(self):
  async def check():
   f=GitHubFlow(None,None,RuntimeError);f.discover=AsyncMock(return_value=[{"routeId":"github"}]);f.call=AsyncMock(side_effect=[{"jobs":[{"id":1,"conclusion":"failure","head_sha":"commit","head_branch":"main"}]},"ModuleNotFoundError: No module named 'httpx'",{"encoding":"base64","content":base64.b64encode(b"uvicorn==0.30.0\n").decode(),"sha":"file-sha"},{"vulns":[]}])
   r=await f.investigate("o/r","123","requirements.txt")
   self.assertEqual(r["sha"],"file-sha");self.assertEqual(r["advisories"][0]["package"],"uvicorn")
   self.assertEqual(f.call.call_args_list[2].kwargs["query"],{"ref":"commit"})
  asyncio.run(check())
 def test_changed_source_prevents_branch_write(self):
  async def check():
   f=GitHubFlow(None,None,RuntimeError);f.call=AsyncMock(return_value={"sha":"changed"})
   run={"repo":"o/r","file_path":"requirements.txt","github_evidence":{"sha":"old","head_branch":"main"}}
   with self.assertRaisesRegex(RuntimeError,"changed"):await f.publish(run)
   self.assertEqual(f.call.await_count,1)
  asyncio.run(check())
 def test_publish_creates_branch_commit_pr_without_merge(self):
  async def check():
   f=GitHubFlow(None,None,RuntimeError);f.call=AsyncMock(side_effect=[{"sha":"old"},{},{},{"html_url":"https://github.com/o/r/pull/1","number":1}])
   run={"id":"abc","repo":"o/r","file_path":"requirements.txt","github_evidence":{"sha":"old","head_sha":"commit","head_branch":"main"},"diagnosis":{"category":"dependency","patched":"httpx\n","reason":"missing import"}}
   r=await f.publish(run);self.assertEqual(r["number"],1)
   self.assertEqual([c.args[0] for c in f.call.call_args_list],["file","branch","write","pr"])
  asyncio.run(check())
