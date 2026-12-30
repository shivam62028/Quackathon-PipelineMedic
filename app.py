from __future__ import annotations
import asyncio
import json
import os
import re
import time
import uuid
import difflib
from pathlib import Path
from typing import Any
from github_flow import GitHubFlow
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
MCP_URL = "https://agentic.tryproduck.com/mcp"
app = FastAPI(title="PipelineMedic AI", version="0.1.0")
runs: dict[str, dict] = {}
lock = asyncio.Lock()

class RouterError(Exception):
    pass

class Produck:
    """Streamable HTTP MCP client. Never forwards credentials to another host."""
    def __init__(self):
        key = os.getenv("PRODUCK_API_KEY", "").strip()
        if not key:
            raise RouterError("PRODUCK_API_KEY is missing from the backend environment.")
        proxy = os.getenv("HTTPS_PROXY") or os.getenv("https_proxy")
        proxy_options = {"proxy": proxy, "trust_env": False} if proxy else {}
        self.http = httpx.AsyncClient(**proxy_options, timeout=httpx.Timeout(45, connect=10), follow_redirects=False,
            headers={"Authorization": f"Bearer {key}", "Accept": "application/json, text/event-stream"})
        self.session = None
        self.version = "2025-03-26"
        self.seq = 0
        self.tools = {}
    async def __aenter__(self):
        try:
            result = await self.rpc("initialize", {"protocolVersion":self.version,"capabilities":{},
                "clientInfo":{"name":"PipelineMedic","version":"0.1.0"}})
            self.version = result.get("protocolVersion",self.version)
            await self.rpc("notifications/initialized",{}, notification=True)
            result = await self.rpc("tools/list",{})
            self.tools = {t["name"]:t for t in result.get("tools",[])}
            return self
        except Exception:
            await self.http.aclose()
            raise
    async def __aexit__(self,*args):
        await self.http.aclose()
    async def rpc(self,method,params,notification=False,retry=False):
        self.seq += 1
        ident = self.seq
        payload = {"jsonrpc":"2.0","method":method,"params":params}
        if not notification: payload["id"]=ident
        headers = {"MCP-Protocol-Version":self.version}
        if self.session: headers["Mcp-Session-Id"]=self.session
        for attempt in range(3 if retry else 1):
            try:
                async with self.http.stream("POST",MCP_URL,json=payload,headers=headers) as res:
                    if res.status_code in (429,502,503,504) and retry and attempt<2:
                        await asyncio.sleep(2**attempt)
                        continue
                    if res.status_code >= 400:
                        raise RouterError(f"Produck returned HTTP {res.status_code}. Check key, permissions and route.")
                    self.session=res.headers.get("Mcp-Session-Id",self.session)
                    if notification: return {}
                    if "text/event-stream" in res.headers.get("content-type",""):
                        chunks=[]
                        async for line in res.aiter_lines():
                            if line.startswith("data:"): chunks.append(line[5:].lstrip())
                            elif not line and chunks:
                                obj=json.loads("\n".join(chunks)); chunks=[]
                                if obj.get("id")==ident: break
                        else:
                            if not chunks: raise RouterError("MCP stream closed before a response.")
                            obj=json.loads("\n".join(chunks))
                    else:
                        obj=json.loads(await res.aread())
                    if obj.get("id")!=ident: raise RouterError("Unexpected MCP response id")
                    if "error" in obj: raise RouterError("MCP error: "+str(obj["error"].get("message","unknown"))[:500])
                    return obj.get("result",{})
            except (httpx.ConnectError,httpx.TimeoutException) as exc:
                if retry and attempt<2:
                    await asyncio.sleep(2**attempt)
                    continue
                raise RouterError("Could not reach Produck or the request timed out.") from exc
        raise RouterError("Retry budget exhausted.")
    async def call(self,name,code,retry=False):
        if name not in self.tools: raise RouterError(f"Router does not expose {name}.")
        schema=self.tools[name].get("inputSchema",{})
        if "code" not in schema.get("properties",{}):
            raise RouterError(f"{name} schema does not expose code. Inspect the discovered schema.")
        result=await self.rpc("tools/call",{"name":name,"arguments":{"code":code}},retry=retry)
        if result.get("isError"): raise RouterError("Produck tool error: "+redact(json.dumps(result.get("content",[])))[:1000])
        return result

def redact(value):
    text=str(value)
    text=re.sub(r"(?i)(bearer\s+)[a-z0-9._~+/-]+",r"\1[REDACTED]",text)
    text=re.sub(r"(?i)(api[_-]?key|token|secret|password)\s*[:=]\s*[^\s,]+",r"\1=[REDACTED]",text)
    return text

def unwrap_router(data):
    if isinstance(data,dict) and "result" in data and "error" in data:
        if data["error"]: raise RouterError("Produck execution failed: "+redact(data["error"])[:800])
        return data["result"]
    return data

def tool_data(result):
    if "structuredContent" in result: return unwrap_router(result["structuredContent"])
    chunks=[x.get("text","") for x in result.get("content",[]) if x.get("type")=="text"]
    if len(chunks)==1:
        try: return unwrap_router(json.loads(chunks[0]))
        except ValueError: return chunks[0]
    return chunks

def trace(run,stage,status,detail="",elapsed=None):
    run["trace"].append({"stage":stage,"status":status,"detail":redact(detail)[:1800],
        "elapsed_ms":elapsed,"time":time.strftime("%H:%M:%S")})

def render_code(template,context):
    """Substitute explicitly JSON-encoded values into operator-reviewed route code."""
    def repl(m):
        k=m.group(1)
        if k not in context: raise RouterError(f"Unknown template field {k}")
        return json.dumps(context[k],ensure_ascii=True)
    return re.sub(r"\{\{([a-z_]+)\}\}",repl,template)

PACKAGES={"fastapi":"fastapi","uvicorn":"uvicorn","httpx":"httpx","requests":"requests",
          "pytest":"pytest","pydantic":"pydantic","yaml":"PyYAML","dotenv":"python-dotenv"}
def diagnose(logs,path,original):
    log=str(logs)
    replacement=original
    reason=""
    category=""
    match=re.search(r"ModuleNotFoundError: No module named ['\"]([a-zA-Z0-9_]+)['\"]",log)
    if match and path=="requirements.txt" and match[1] in PACKAGES:
        package=PACKAGES[match[1]]
        if not any(re.match(r"^"+re.escape(package)+r"(?:\s|[<>=!~;\[]|$)",line.strip(),re.I) for line in original.splitlines()):
            replacement=original.rstrip()+"\n"+package+"\n"
            reason=f"The test imports {match[1]} but {package} is absent from requirements.txt."
            category="Missing Python dependency"
    elif re.search(r"(unknown command|missing script).*build",log,re.I) and path.startswith(".github/workflows/"):
        replacement=re.sub(r"(?m)^(\s*(?:-\s*)?run:\s*)npm build\s*$",r"\1npm run build",original)
        reason="The workflow invokes npm build rather than the package's build script."
        category="Incorrect build command"
    elif re.search(r"(pytest: command not found|pytest.*not recognized)",log,re.I) and path.startswith(".github/workflows/"):
        replacement=re.sub(r"(?m)^(\s*(?:-\s*)?run:\s*)pytest(\s.*)?$",r"\1python -m pytest\2",original)
        reason="The workflow invokes pytest directly. Use the installed Python environment's module entrypoint."
        category="Incorrect test entrypoint"
    if replacement==original:
        return {"category":"Needs investigation","reason":"No supported safe repair matched the evidence. Escalate to a developer.","diff":"","patched":original,"eligible":False}
    diff="".join(difflib.unified_diff(original.splitlines(True),replacement.splitlines(True),
          fromfile="a/"+path,tofile="b/"+path))
    return {"category":category,"reason":reason,"diff":diff,"patched":replacement,"eligible":True}

class SearchBody(BaseModel):
    code:str=Field(min_length=1,max_length=12000)
class RunBody(BaseModel):
    mode:str="demo"
    scenario:str="dependency"
    simulate_recovery:bool=True
    repo:str="demo/python-api"
    run_id:str="1482"
    file_path:str="requirements.txt"
    search_code:str=""
    logs_code:str=""
    file_code:str=""
    second_service_code:str=""
    second_service_name:str=""
class ActionBody(BaseModel):
    code:str=Field(default="",max_length=12000)
    approved:bool=False

def normalize_repo(value):
    value=value.strip().rstrip("/")
    if value.startswith(("https://", "http://")):
        from urllib.parse import urlparse
        parsed=urlparse(value)
        if parsed.hostname!="github.com" or parsed.username or parsed.password:
            raise HTTPException(400,"Use a github.com repository URL or owner/repository.")
        parts=parsed.path.strip("/").split("/")
        if len(parts)<2: raise HTTPException(400,"Repository URL needs owner and repository.")
        value="/".join(parts[:2])
    if value.endswith(".git"): value=value[:-4]
    if not re.fullmatch(r"[\w.-]+/[\w.-]+",value):
        raise HTTPException(400,"Enter owner/repository or paste its GitHub URL.")
    return value

def valid_path(p):
    return p=="requirements.txt" or bool(re.fullmatch(r"\.github/workflows/[A-Za-z0-9_.-]+\.ya?ml",p))

async def execute_step(run,router,label,template,ctx,retry=False):
    start=time.monotonic()
    try:
        data=tool_data(await router.call("execute",render_code(template,ctx),retry=retry))
        trace(run,label,"ok","Router returned a response",round((time.monotonic()-start)*1000))
        return data
    except Exception as exc:
        trace(run,label,"failed",str(exc),round((time.monotonic()-start)*1000))
        raise

def extract(data,field):
    if isinstance(data,str): return data
    if isinstance(data,dict) and isinstance(data.get(field),str): return data[field]
    raise RouterError(f"Route response must return a string or an object containing {field}. Adjust route code to extract that field.")

@app.get("/api/status")
async def status(): return {"key_configured":bool(os.getenv("PRODUCK_API_KEY")),"router":MCP_URL,"live_verified":False}
@app.get("/api/tools")
async def list_tools():
    try:
        async with Produck() as r: return {"tools":list(r.tools.values())}
    except Exception as exc: raise HTTPException(502,redact(exc))

@app.post("/api/discover")
async def discover(body:SearchBody):
    try:
        async with Produck() as r:
            result=await r.call("search",body.code,retry=True)
            return {"result":redact(json.dumps(tool_data(result),ensure_ascii=False))}
    except Exception as exc: raise HTTPException(502,redact(exc))

@app.post("/api/runs")
async def run_repair(body:RunBody):
    if body.mode not in ("demo","live"): raise HTTPException(400,"Invalid mode")
    if body.scenario not in ("dependency","npm","pytest"): raise HTTPException(400,"Unknown demo scenario")
    if body.mode=="demo":
        body.file_path="requirements.txt" if body.scenario=="dependency" else ".github/workflows/ci.yml"
    if not valid_path(body.file_path): raise HTTPException(400,"Only requirements.txt or a workflow YAML file is supported.")
    body.repo=normalize_repo(body.repo)
    if body.mode=="live" and not body.run_id.isdecimal(): raise HTTPException(400,"CI run ID must be the number in /actions/runs/NUMBER.")
    run={"id":uuid.uuid4().hex[:10],"repo":body.repo,"run_id":body.run_id,"mode":body.mode,
         "file_path":body.file_path,"status":"investigating","trace":[],"diagnosis":None,"created":time.time()}
    async with lock: runs[run["id"]]=run
    ctx={"repo":body.repo,"run_id":body.run_id,"file_path":body.file_path}
    try:
        if body.mode=="demo":
            trace(run,"Detect failing pipeline","ok","Simulated fixture; no external API called")
            logs="ModuleNotFoundError: No module named 'fastapi'"
            file="uvicorn==0.30.0\n"
            if body.scenario=="npm":
                logs="npm error Unknown command: build"; file="steps:\n  - run: npm build\n"
            elif body.scenario=="pytest":
                logs="pytest: command not found"; file="steps:\n  - run: pytest -q\n"
            if body.simulate_recovery:
                trace(run,"Read CI evidence (attempt 1)","warning","SIMULATION: HTTP 503 from upstream; a read can be retried.")
                trace(run,"Read CI evidence (attempt 2)","ok","SIMULATION: upstream recovered; fixture retrieved.")
            trace(run,"Read build logs + file","ok","Local demonstration data")
        elif not body.logs_code and not body.file_code:
            async with Produck() as router:
                flow=GitHubFlow(router,tool_data,RouterError)
                evidence=await flow.investigate(body.repo,body.run_id,body.file_path)
                run["github_evidence"]={k:v for k,v in evidence.items() if k not in ("logs","content")}
                run["discovery_evidence"]=redact(evidence["discovery"])[:3000]
                run["second_service_evidence"]=redact(evidence["advisories"])[:3000]
                logs,file=evidence["logs"],evidence["content"]
                trace(run,"GitHub investigation + OSV","ok","Real provider responses received")
        else:
            if not (body.search_code and body.logs_code and body.file_code and body.second_service_code and body.second_service_name): raise RouterError("Live mode requires discovery code, CI logs, repository file and a verified second-service read route.")
            trace(run,"Connect hosted MCP","running")
            async with Produck() as r:
                trace(run,"Connect hosted MCP","ok","Available tools: "+", ".join(r.tools))
                started=time.monotonic()
                discovered=tool_data(await r.call("search",render_code(body.search_code,ctx),retry=True))
                if not discovered: raise RouterError("Route discovery returned no evidence.")
                run["discovery_evidence"]=redact(discovered)[:3000]
                trace(run,"Discover API routes","ok","Search returned route evidence",round((time.monotonic()-started)*1000))
                logs=extract(await execute_step(run,r,"Get CI failure logs",body.logs_code,ctx,retry=True),"logs")
                file=extract(await execute_step(run,r,"Read repository file",body.file_code,ctx,retry=True),"content")
                if body.second_service_code:
                    if not body.second_service_name: raise RouterError("Name the independent second service.")
                    ctx["logs"]=redact(logs)[:6000]
                    evidence=await execute_step(run,r,"Read "+body.second_service_name,body.second_service_code,ctx,retry=True)
                    run["second_service_evidence"]=redact(evidence)[:3000]
        if len(file)>100_000 or len(logs)>1_000_000: raise RouterError("Input exceeds inspection limits.")
        run["logs"]=redact(logs)[:20000]
        run["diagnosis"]=diagnose(logs,body.file_path,file)
        trace(run,"Diagnose failure","ok",run["diagnosis"]["category"])
        if run["diagnosis"]["eligible"]:
            rerun=diagnose(logs,body.file_path,run["diagnosis"]["patched"])
            if rerun["eligible"]: raise RouterError("Patch did not pass idempotence check.")
            trace(run,"Validate proposed patch","ok","Static/idempotence check only; CI verification still required.")
            if run["diagnosis"]["category"]=="Missing Python dependency":
                trace(run,"Dependency safety policy","warning","Known-package allowlist matched. This is not a malware scan. Review package provenance, pinned version and advisories before publishing.")
            trace(run,"Repair scope","ok","Only dependency manifest or workflow command. No test changes or automatic merge.")
            run["status"]="awaiting approval"
        else:
            trace(run,"Escalate","warning","Unsupported or already repaired")
            run["status"]="needs developer"
    except Exception as exc:
        run["status"]="failed"; trace(run,"Run stopped","failed",str(exc))
    return run

@app.get("/api/runs")
async def history(): return list(reversed(list(runs.values())))
@app.get("/api/runs/{ident}")
async def get_run(ident:str):
    if ident not in runs: raise HTTPException(404,"Run not found")
    return runs[ident]

@app.post("/api/runs/{ident}/repair")
async def approve_repair(ident:str,body:ActionBody):
    run=await get_run(ident)
    if not body.approved: raise HTTPException(400,"Explicit approval is required.")
    if run["mode"]!="live": raise HTTPException(400,"Demo mode never writes externally.")
    async with lock:
        if run["status"]!="awaiting approval" or not run["diagnosis"]["eligible"]: raise HTTPException(409,"Run is not awaiting repair.")
        run["status"]="publishing"
    # The operator supplies and approves the actual discovered write route.
    # No automatic retries of external mutations.
    ctx={"repo":run["repo"],"run_id":run["run_id"],"file_path":run["file_path"],
         "patched":run["diagnosis"]["patched"],"diff":run["diagnosis"]["diff"],
         "branch":"pipelinemedic/"+ident,"reason":run["diagnosis"]["reason"]}
    try:
        async with Produck() as router:
            if run.get("github_evidence") and not body.code:
                data=await GitHubFlow(router,tool_data,RouterError).publish(run)
                run["pull_request"]=data
            else:
                if not body.code: raise RouterError("Custom investigation requires a reviewed publication snippet")
                data=await execute_step(run,router,"Approved repair PR route",body.code,ctx)
            run["write_receipt"]=redact(data)[:5000]
            run["status"]="repair submitted · verify CI"
    except Exception as exc:
        trace(run,"Publication stopped","failed",str(exc)); run["status"]="publication failed · inspect remote state"
    return run

class PreflightBody(BaseModel):
    repo:str=Field(default="shivam62028/Quackathon-PipelineMedic",max_length=200)

@app.post("/api/produck/preflight")
async def produck_preflight(body:PreflightBody):
    body.repo=normalize_repo(body.repo)
    owner,repo=body.repo.split("/")
    report={"simulated":False,"repo":body.repo,"checks":[],"repair_ready":False}
    try:
        async with Produck() as router:
            report["checks"].append({"name":"Hosted MCP connection","ok":True,"detail":", ".join(router.tools)})
            flow=GitHubFlow(router,tool_data,RouterError)
            try:
                routes=await flow.discover()
                report["routes"]=routes
                report["checks"].append({"name":"Produck search","ok":True,"detail":"Discovered GitHub and OSV route schemas"})
            except Exception as exc:
                report["checks"].append({"name":"Produck search","ok":False,"detail":redact(exc)})
            for name,kind,params,request_body,query in [
                ("GitHub Actions read","runs",{"owner":owner,"repo":repo},None,{"per_page":1}),
                ("GitHub repository file read","file",{"owner":owner,"repo":repo,"path":"requirements.txt"},None,None),
                ("OSV dependency advisory lookup","osv",None,{"package":{"name":"httpx","ecosystem":"PyPI"},"version":"0.28.1"},None)]:
                try:
                    await flow.call(kind,params,request_body,query)
                    report["checks"].append({"name":name,"ok":True,"detail":"Real execute call returned a successful provider response"})
                except Exception as exc:
                    report["checks"].append({"name":name,"ok":False,"detail":redact(exc)})
            report["read_ready"]=all(c["ok"] for c in report["checks"])
            report["note"]="Read checks only. Log retrieval, PR publication and repaired CI still need end-to-end verification."
    except Exception as exc:
        report["checks"].append({"name":"Hosted MCP connection","ok":False,"detail":redact(exc)})
    return report

app.mount("/",StaticFiles(directory=ROOT/"static",html=True),name="static")

