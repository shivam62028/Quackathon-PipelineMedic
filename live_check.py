"""Read-only live Produck verification. Never creates repositories or writes files remotely."""
import asyncio
import json
from datetime import datetime, timezone
from pathlib import Path
from app import Produck, tool_data, redact

async def main():
    report = {"simulated": False, "timestamp": datetime.now(timezone.utc).isoformat(), "checks": []}
    async with Produck() as router:
        report["tools"] = list(router.tools)
        discovery = "async () => ({github:await produck.getRoute('github:get:/repos/{owner}/{repo}'),osv:await produck.getRoute('osv:post:/v1/query'),actions:await produck.getRoute('github:get:/repos/{owner}/{repo}/actions/runs')})"
        routes = tool_data(await router.call("search", discovery, retry=True))
        report["discovery"] = {name:{k:r.get(k) for k in ("routeId","auth_status","auth_policy")} for name,r in routes.items()}
        checks = [
            ("github_public", "async () => {const r=await produck.call({route_id:'github:get:/repos/{owner}/{repo}',path_params:{owner:'shivam62028',repo:'DoCoDeGo-Project-Bill-Splitter-'}});return {status:r.status,repository:r.body.full_name};}"),
            ("osv", "async () => await produck.call({route_id:'osv:post:/v1/query',body:{package:{name:'httpx',ecosystem:'PyPI'},version:'0.28.1'}})"),
            ("github_auth", "async () => {const r=await produck.call({route_id:'github:get:/user'});return {status:r.status,login:r.body.login};}")
        ]
        for name,code in checks:
            print("Testing", name, flush=True)
            try:
                response=tool_data(await router.call("execute", code))
                report["checks"].append({"name":name,"response":response})
            except Exception as exc:
                report["checks"].append({"name":name,"error":redact(exc)})
            Path("live-execution.json").write_text(json.dumps(report,indent=2),encoding="utf-8")
    print(json.dumps(report,indent=2))

if __name__ == "__main__":
    asyncio.run(main())
