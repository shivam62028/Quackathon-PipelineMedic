import unittest
import asyncio
import json
import httpx
from app import Produck, RouterError, tool_data, app
from tests.support import TestClient
class FlowTests(unittest.TestCase):
    def test_real_router_envelope(self):
        from app import unwrap_router
        self.assertEqual(unwrap_router({"result":{"status":200},"error":None}),{"status":200})
        with self.assertRaises(RouterError): unwrap_router({"result":None,"error":"denied"})
    def test_demo_complete(self):
        with TestClient(app) as c:
            result=c.post("/api/runs",json={"mode":"demo"}).json()
            self.assertEqual(result["status"],"awaiting approval")
            self.assertEqual(result["mode"],"demo")
            self.assertTrue(result["diagnosis"]["eligible"])
            self.assertEqual(c.post("/api/runs/"+result["id"]+"/repair",json={"code":"example","approved":True}).status_code,400)
    def test_three_demo_scenarios_and_recovery(self):
        with TestClient(app) as c:
            for scenario, expected in [("dependency","Missing Python dependency"),("npm","Incorrect build command"),("pytest","Incorrect test entrypoint")]:
                result=c.post("/api/runs",json={"mode":"demo","scenario":scenario}).json()
                self.assertEqual(result["diagnosis"]["category"],expected)
                self.assertTrue(any("SIMULATION: HTTP 503" in t["detail"] for t in result["trace"]))
                self.assertTrue(any("upstream recovered" in t["detail"] for t in result["trace"]))
    def test_live_missing_bindings_fails(self):
        from unittest.mock import patch
        with patch.dict("os.environ", {"PRODUCK_API_KEY": ""}), TestClient(app) as c:
            result=c.post("/api/runs",json={"mode":"live","repo":"owner/repo"}).json()
            self.assertEqual(result["status"],"failed")
            self.assertIsNone(result["diagnosis"])
    def test_read_retry_and_no_write_retry(self):
        from unittest.mock import patch, AsyncMock
        async def check():
            with patch.dict("os.environ",{"PRODUCK_API_KEY":"test-only"}):
                r=Produck(); await r.http.aclose(); calls=[]
                def handler(req):
                    msg=json.loads(req.content); calls.append(msg)
                    if len(calls)==1: return httpx.Response(503)
                    return httpx.Response(200,json={"jsonrpc":"2.0","id":msg["id"],"result":{"ok":True}})
                r.http=httpx.AsyncClient(transport=httpx.MockTransport(handler))
                with patch("app.asyncio.sleep",new_callable=AsyncMock):
                    self.assertEqual(await r.rpc("tools/call",{},retry=True),{"ok":True})
                self.assertEqual(len(calls),2)
                calls.clear()
                with self.assertRaises(RouterError): await r.rpc("tools/call",{},retry=False)
                self.assertEqual(len(calls),1)
                await r.http.aclose()
        asyncio.run(check())
    def test_mcp_handshake_and_tool(self):
        async def check():
            import os
            old=os.environ.get("PRODUCK_API_KEY")
            os.environ["PRODUCK_API_KEY"]="test-only"
            try:
                r=Produck()
                await r.http.aclose()
                seen=[]
                def handler(req):
                    msg=json.loads(req.content);seen.append(msg["method"])
                    self.assertEqual(req.url.host,"agentic.tryproduck.com")
                    if msg["method"]=="initialize":
                        return httpx.Response(200,json={"jsonrpc":"2.0","id":msg["id"],"result":{"protocolVersion":"2025-03-26"}},headers={"Mcp-Session-Id":"test"})
                    if msg["method"]=="notifications/initialized":return httpx.Response(202)
                    if msg["method"]=="tools/list":
                        self.assertEqual(req.headers.get("Mcp-Session-Id"),"test")
                        return httpx.Response(200,json={"jsonrpc":"2.0","id":msg["id"],"result":{"tools":[{"name":"search","inputSchema":{"properties":{"code":{"type":"string"}}}}]}})
                    return httpx.Response(200,headers={"content-type":"text/event-stream"},text="data: "+json.dumps({"jsonrpc":"2.0","id":msg["id"],"result":{"content":[{"type":"text","text":"route"}]}})+"\n\n")
                r.http=httpx.AsyncClient(transport=httpx.MockTransport(handler))
                async with r:
                    self.assertEqual(tool_data(await r.call("search","sample")), "route")
                self.assertEqual(seen,["initialize","notifications/initialized","tools/list","tools/call"])
            finally:
                if old is None:os.environ.pop("PRODUCK_API_KEY",None)
                else:os.environ["PRODUCK_API_KEY"]=old
        asyncio.run(check())
if __name__=="__main__":unittest.main()
