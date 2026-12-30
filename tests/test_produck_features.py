import asyncio
import base64
import unittest
from unittest.mock import AsyncMock
from fastapi.testclient import TestClient
from github_flow import GitHubFlow
from app import app

class ProduckFeatures(unittest.TestCase):
 def test_repository_catalog_supports_produck_wrapper(self):
  async def check():
   f=GitHubFlow(None,None,RuntimeError);f.call=AsyncMock(return_value={"repositories":[{"full_name":"owner/repo","private":False,"secret":"not exported"}]})
   self.assertEqual(await f.repositories(),[{"name":"owner/repo","private":False}])
   self.assertEqual(f.call.call_args.kwargs["query"]["per_page"],5)
  asyncio.run(check())
 def test_failed_run_picker_queries_failures(self):
  async def check():
   f=GitHubFlow(None,None,RuntimeError);f.call=AsyncMock(return_value={"workflow_runs":[{"id":123,"conclusion":"failure"}]})
   self.assertEqual((await f.failed_runs("o/r"))[0]["id"],123)
   self.assertEqual(f.call.call_args.kwargs["query"]["status"],"failure")
  asyncio.run(check())
 def test_audit_is_bounded_and_exact_versions_only(self):
  async def check():
   f=GitHubFlow(None,None,RuntimeError)
   manifest="requests>=2\n"+"".join("package"+str(i)+"==1.0\n" for i in range(12))
   f.call=AsyncMock(return_value={"encoding":"base64","sha":"sha","content":base64.b64encode(manifest.encode()).decode()})
   f.advisories=AsyncMock(return_value={"advisories":[{"id":"OSV-EXAMPLE"}]})
   r=await f.audit_dependencies("o/r","main")
   self.assertEqual(r["checked"],10);self.assertEqual(r["total_pinned"],12)
   self.assertEqual(f.advisories.await_count,10)
   self.assertEqual(r["results"][0]["advisory_ids"],["OSV-EXAMPLE"])
  asyncio.run(check())
 def test_denied_route_records_failed_attempt_without_execute(self):
  async def check():
   events=[];router=type("Router",(),{})();router.call=AsyncMock()
   f=GitHubFlow(router,lambda x:x,RuntimeError,on_event=events.append);f.auth={"runs":"connect_required"}
   with self.assertRaises(RuntimeError):await f.call("runs",{})
   router.call.assert_not_awaited();self.assertEqual(events[0]["outcome"],"failed");self.assertIsNone(events[0]["transport"])
  asyncio.run(check())
 def test_demo_evidence_is_labeled_and_omits_source(self):
  with TestClient(app) as c:
   run=c.post("/api/runs",json={"mode":"demo"}).json()
   r=c.get("/api/runs/"+run["id"]+"/evidence")
   self.assertEqual(r.status_code,200);self.assertEqual(r.json()["mode"],"demo")
   self.assertNotIn("logs",r.json());self.assertNotIn("diagnosis",r.json())
   self.assertEqual(r.json()["counts"]["provider_operations"],0)
 def test_catalog_rejects_invalid_repository_before_network(self):
  with TestClient(app) as c:
   self.assertEqual(c.get("/api/produck/failed-runs",params={"repo":"https://example.com/o/r"}).status_code,400)
