from __future__ import annotations
import asyncio
import json
import os
import re
import time
import atexit
import uuid
import difflib
from pathlib import Path
from typing import Any
from run_store import RunStore
from runtime_identity import LOADED_BUILD
from file_support import DEMOS, capabilities as file_capabilities, diagnose as diagnose_file, valid_path as supported_path
from sandbox_runner import DockerSandbox, SandboxError, patch_digest, source_path
from sandbox_snapshot import prepare as prepare_sandbox
from github_flow import APP_TOOLS, REQUIRED, ROUTES, GitHubFlow
from produck_apps import ProduckAppTools
import httpx
from fastapi import FastAPI, HTTPException
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parent
MCP_URL = "https://agentic.tryproduck.com/mcp"
app = FastAPI(title="PipelineMedic AI", version="0.1.0")
store = RunStore(os.getenv("PIPELINEMEDIC_DB", str(ROOT / ".local" / "runs.sqlite3")))
atexit.register(store.close)
runs: dict[str, dict] = store.load()
lock = asyncio.Lock()
sandbox_lock = asyncio.Lock()

def checkpoint(run):
    store.save(run)

def review_evidence(run, logs):
    """Excerpts are citations, not confidence scores or a claim that CI passed."""
    diagnosis = run["diagnosis"]
    patterns = {
        "Missing Python dependency": r"ModuleNotFoundError: No module named",
        "Incorrect build command": r"(?i)(unknown command|missing script).*build",
        "Incorrect test entrypoint": r"(?i)pytest.*(not found|not recognized)",
        "JSON trailing comma":r"(?i)(JSON|Unexpected token|Expected property)",
        "Python print syntax":r"(?i)(SyntaxError|Missing parentheses)",
    }
    pattern = patterns.get(diagnosis["category"],r"(?i)(error|exception|traceback|failed)")
    evidence = []
    if pattern:
        for number, line in enumerate(str(logs).splitlines(), 1):
            if re.search(pattern, line):
                evidence.append({"line": number, "text": redact(line)[:700]})
            if len(evidence) >= 3:
                break
    related = [
        {"id": previous["id"], "repo": previous["repo"], "pr": previous.get("pull_request", {}).get("url")}
        for previous in runs.values()
        if previous["id"] != run["id"] and previous.get("mode") == "live"
        and previous.get("ci", {}).get("state") == "passed"
        and previous.get("diagnosis", {}).get("category") == diagnosis["category"]
    ][-3:]
    return {
        "source": "simulated fixture" if run["mode"] == "demo" else "retrieved CI log",
        "evidence": evidence,
        "scope": {"file": run["file_path"], "files": 1 if diagnosis["eligible"] else 0, "tests_edited": False},
        "validation": "Static rule and idempotence checks; CI success is established separately.",
        "dependency": run.get("dependency_check"),
        "related_verified_repairs": related,
        "uncertainty": "Known advisory checks do not guarantee package safety. Unsupported failures are escalated.",
    }

class RouterError(Exception):
    """stage names the failing layer. ambiguous: the request was sent, but its outcome is not known."""
    stage="execution"
    ambiguous=False
    def __init__(self,message="",stage=None,ambiguous=None):
        super().__init__(message)
        if stage: self.stage=stage
        if ambiguous is not None: self.ambiguous=ambiguous

class RouteNotConnected(RouterError):
    """The API key is valid, but Produck has no provider connection bound to the called route."""
    stage="authorization"

def http_failure(status,raw):
    """Turn a Produck HTTP error into an error that names the layer that refused the request."""
    try: error=json.loads(raw).get("error")
    except (ValueError,AttributeError): error=None
    if isinstance(error,dict):
        detail=redact(error.get("message","unknown"))[:300]
        if status==401:
            return RouteNotConnected(f"Produck refused this route (HTTP 401: {detail}). The API key was accepted; "
                "the route has no bound provider connection. The provider was not called.")
        return RouterError(f"Produck returned HTTP {status}: {detail}",ambiguous=status>=500)
    if status==401: return RouterError("The Produck API key was rejected (HTTP 401). Check PRODUCK_API_KEY, then restart this backend.",stage="auth")
    return RouterError(f"Produck returned HTTP {status}"+(f": {redact(error)[:300]}" if error else "."),ambiguous=status>=500)

def retry_delay(status,raw,attempt):
    """Honour Produck's rate-limit hint, capped at one minute."""
    if status==429:
        try: return min(max(float(json.loads(raw)["retry_after_seconds"]),0),60)
        except (ValueError,KeyError,TypeError): pass
    return 2**attempt

def user_env_key():
    """PRODUCK_API_KEY saved in the Windows User environment. Used for comparison only; never returned to a client."""
    if os.name!="nt": return ""
    import winreg
    try:
        with winreg.OpenKey(winreg.HKEY_CURRENT_USER,"Environment") as handle:
            return str(winreg.QueryValueEx(handle,"PRODUCK_API_KEY")[0]).strip()
    except OSError: return ""

class Produck:
    """Streamable HTTP MCP client. Never forwards credentials to another host."""
    def __init__(self):
        key = os.getenv("PRODUCK_API_KEY", "").strip()
        if not key:
            raise RouterError("PRODUCK_API_KEY is missing from the backend environment."+(" It is set in your Windows User environment, so restart with Start-PipelineMedic.cmd." if user_env_key() else ""),stage="auth")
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
        except Exception as exc:
            await self.http.aclose()
            if isinstance(exc,RouterError): exc.stage="auth"  # No usable session, so nothing after this was tried.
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
                    if res.status_code >= 400:
                        raw=await res.aread()
                        if res.status_code in (429,502,503,504) and retry and attempt<2:
                            await asyncio.sleep(retry_delay(res.status_code,raw,attempt))
                            continue
                        raise http_failure(res.status_code,raw)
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
                            if not chunks: raise RouterError("MCP stream closed before a response.",ambiguous=True)
                            obj=json.loads("\n".join(chunks))
                    else:
                        obj=json.loads(await res.aread())
                    if obj.get("id")!=ident: raise RouterError("Unexpected MCP response id",ambiguous=True)
                    if "error" in obj: raise RouterError("MCP error: "+str(obj["error"].get("message","unknown"))[:500])
                    return obj.get("result",{})
            except httpx.TransportError as exc:
                if retry and attempt<2:
                    await asyncio.sleep(2**attempt)
                    continue
                if isinstance(exc,(httpx.ConnectError,httpx.ConnectTimeout,httpx.PoolTimeout)):
                    raise RouterError("Could not reach Produck; the request was not sent.") from exc
                raise RouterError("The connection to Produck was lost before a response arrived.",ambiguous=True) from exc
            except ValueError as exc:
                raise RouterError("Produck sent an unreadable response.",ambiguous=True) from exc
        raise RouterError("Retry budget exhausted.")
    async def call(self,name,code,retry=False):
        if name not in self.tools: raise RouterError(f"Router does not expose {name}.")
        schema=self.tools[name].get("inputSchema",{})
        if "code" not in schema.get("properties",{}):
            raise RouterError(f"{name} schema does not expose code. Inspect the discovered schema.")
        result=await self.rpc("tools/call",{"name":name,"arguments":{"code":code}},retry=retry)
        if result.get("isError"): raise RouterError("Produck tool error: "+redact(json.dumps(result.get("content",[])))[:1000],ambiguous=True)
        return result

def redact(value):
    text=str(value)
    text=re.sub(r"(?i)(bearer\s+)[a-z0-9._~+/-]+",r"\1[REDACTED]",text)
    text=re.sub(r"\b(gh[opsur]_|github_pat_)\w+","[REDACTED]",text)
    text=re.sub(r'(?i)(api[_-]?key|token|secret|password)(["\']?)\s*[:=]\s*["\']?[^\s,"\']+["\']?',r"\1\2=[REDACTED]",text)
    return text

def unwrap_router(data):
    if isinstance(data,dict) and "result" in data and "error" in data:
        if data["error"]: raise RouterError("Produck execution failed: "+redact(data["error"])[:800],ambiguous=True)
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

STAGES=(("backend","Backend"),("auth","Produck authentication"),("discovery","Route discovery"),
        ("authorization","GitHub route authorization"),("execution","Provider execution"),
        ("evidence","Complete evidence"),("publication","Repair publication"),("ci","Repair CI"))

def new_statuses():
    """One status per layer, so that a working layer never vouches for the next one."""
    rows=[{"stage":k,"label":label,"state":"not_run","detail":"Not checked."} for k,label in STAGES]
    rows[0].update(state="ok",detail="PipelineMedic answered this request.")
    return rows

def set_status(statuses,stage,state,detail=""):
    """state: ok, failed, unknown, pending or not_run."""
    row=next(s for s in statuses if s["stage"]==stage)
    row.update(state=state,detail=redact(detail)[:600])

def record_failure(statuses,exc):
    set_status(statuses,getattr(exc,"stage","execution"),"failed",str(exc) or type(exc).__name__)

def missing_transport(flow):
    return [kind for kind in REQUIRED if not flow.transport(kind)]

def authorize(statuses,flow):
    """Report which GitHub operations this process can really run, and why the others cannot."""
    missing=missing_transport(flow)
    if missing:
        why=getattr(flow.apps,"problem",None) or "Produck has no connection bound to these routes."
        set_status(statuses,"authorization","failed","No transport for: "+", ".join(missing)+". "+why)
    else:
        by_app=sum(flow.transport(k)=="app" for k in REQUIRED)
        set_status(statuses,"authorization","ok",f"{len(REQUIRED)-by_app} operations by hosted execute, {by_app} by Produck app tools.")
    return missing

def render_code(template,context):
    """Substitute explicitly JSON-encoded values into operator-reviewed route code."""
    def repl(m):
        k=m.group(1)
        if k not in context: raise RouterError(f"Unknown template field {k}")
        return json.dumps(context[k],ensure_ascii=True)
    return re.sub(r"\{\{([a-z_]+)\}\}",repl,template)

# Import name -> reviewed PyPI package and exact version. A repair pins the version so that the
# OSV lookup covers what CI installs. Versions checked on PyPI 2026-12-31.
PACKAGES={"fastapi":("fastapi","0.170.8"),"uvicorn":("uvicorn","0.58.0"),"httpx":("httpx","0.29.0"),
          "requests":("requests","2.34.2"),"pytest":("pytest","9.2.0"),"pydantic":("pydantic","2.14.4"),
          "yaml":("PyYAML","6.0.5"),"dotenv":("python-dotenv","1.2.5")}
def diagnose(logs,path,original):
    return diagnose_file(logs,path,original,PACKAGES)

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
    return supported_path(p)

@app.get("/api/file-support")
async def file_support():
    return file_capabilities()

async def execute_step(run,router,label,template,ctx,retry=False):
    start=time.monotonic()
    try:
        data=tool_data(await router.call("execute",render_code(template,ctx),retry=retry))
        trace(run,label,"ok","Router returned a response",round((time.monotonic()-start)*1000))
        return data
    except Exception as exc:
        trace(run,label,"failed",str(exc),round((time.monotonic()-start)*1000))
        raise

def route_trace(run):
    """Record which Produck transport served each provider call."""
    return lambda kind,via: trace(run,"Provider call: "+kind,"ok",via)

def extract(data,field):
    if isinstance(data,str): return data
    if isinstance(data,dict) and isinstance(data.get(field),str): return data[field]
    raise RouterError(f"Route response must return a string or an object containing {field}. Adjust route code to extract that field.")

@app.get("/api/status")
async def status():
    key,saved=os.getenv("PRODUCK_API_KEY","").strip(),user_env_key()
    return {"build_id":LOADED_BUILD,"key_configured":bool(key),"restart_needed":bool(saved and not key),
        "key_matches_user_environment":key==saved if key and saved else None,"router":MCP_URL,"live_verified":False,"sandbox_supported":True,"sandbox_required":os.getenv("PIPELINEMEDIC_REQUIRE_SANDBOX")=="1"}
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
    if body.scenario not in DEMOS: raise HTTPException(400,"Unknown demo scenario")
    if body.mode=="demo":
        body.file_path=DEMOS[body.scenario]["path"]
    body.file_path=body.file_path.strip()
    if not valid_path(body.file_path): raise HTTPException(400,"Use a supported relative source/config path, such as src/app.py, package.json, pyproject.toml or Dockerfile. Traversal, secret files and binaries are blocked.")
    body.repo=normalize_repo(body.repo)
    if body.mode=="live" and not body.run_id.isdecimal(): raise HTTPException(400,"CI run ID must be the number in /actions/runs/NUMBER.")
    run={"id":uuid.uuid4().hex[:10],"build_id":LOADED_BUILD,"repo":body.repo,"run_id":body.run_id,"mode":body.mode,
         "file_path":body.file_path,"status":"investigating","trace":[],"diagnosis":None,"created":time.time()}
    if body.mode=="live": run["statuses"]=new_statuses()
    async with lock: runs[run["id"]]=run
    checkpoint(run)
    ctx={"repo":body.repo,"run_id":body.run_id,"file_path":body.file_path}
    try:
        if body.mode=="demo":
            trace(run,"Detect failing pipeline","ok","Simulated fixture; no external API called")
            example=DEMOS[body.scenario]
            logs,file=example["logs"],example["source"]
            if body.simulate_recovery:
                trace(run,"Read CI evidence (attempt 1)","warning","SIMULATION: HTTP 503 from upstream; a read can be retried.")
                trace(run,"Read CI evidence (attempt 2)","ok","SIMULATION: upstream recovered; fixture retrieved.")
            trace(run,"Read build logs + file","ok","Local demonstration data")
        elif not body.logs_code and not body.file_code:
            async with Produck() as router, ProduckAppTools() as apps:
                set_status(run["statuses"],"auth","ok","Produck accepted the API key.")
                flow=GitHubFlow(router,tool_data,RouterError,apps,route_trace(run),lambda event: run.setdefault("provider_calls",[]).append(event))
                await flow.check_accounts()
                await flow.discover()
                set_status(run["statuses"],"discovery","ok",f"{len(flow.auth)} of {len(ROUTES)} routes found.")
                authorize(run["statuses"],flow)
                evidence=await flow.investigate(body.repo,body.run_id,body.file_path)
                evidence["commit"]=await flow.commit_summary(body.repo,evidence["head_sha"])
                # OSV must cover the version the patch adds, not only versions already pinned.
                added=diagnose(evidence["logs"],body.file_path,evidence["content"])["added"]
                if added: run["dependency_check"]=await flow.advisories(added["name"],added["version"])
                run["github_evidence"]={k:v for k,v in evidence.items() if k not in ("logs","content")}
                run["discovery_evidence"]=redact(evidence["discovery"])[:3000]
                run["second_service_evidence"]=redact(evidence["advisories"])[:3000]
                logs,file=evidence["logs"],evidence["content"]
                set_status(run["statuses"],"execution","ok",f"GitHub source/log reads completed; {len(evidence['advisories'])+int(bool(added))} dependency advisory lookups performed.")
                set_status(run["statuses"],"evidence","ok","Commit SHA, file SHA and contents, logs and advisories arrived whole.")
                trace(run,"Live source investigation","ok","Real GitHub evidence received; advisory results are listed separately when applicable.")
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
        check=run.get("dependency_check")
        if check:
            ids=", ".join(str(a.get("id","unknown")) for a in check["advisories"])
            trace(run,"OSV check of added dependency","warning" if ids else "ok",f"{check['package']} {check['version']}: "+(ids or "no known advisories (not a malware scan)"))
            if ids: run["diagnosis"].update(eligible=False,reason=f"{check['package']} {check['version']} has known advisories: {ids}. A developer must choose a version.")
        if run["diagnosis"]["eligible"]:
            rerun=diagnose(logs,body.file_path,run["diagnosis"]["patched"])
            if rerun["eligible"]: raise RouterError("Patch did not pass idempotence check.")
            trace(run,"Validate proposed patch","ok","Static/idempotence check only; CI verification still required.")
            if run["diagnosis"]["category"]=="Missing Python dependency":
                trace(run,"Dependency safety policy","warning","Known-package allowlist matched. This is not a malware scan. Review package provenance, pinned version and advisories before publishing.")
            trace(run,"Repair scope","ok","One selected source/config file. No test or lockfile edits, no automatic merge.")
            run["status"]="awaiting approval"
        else:
            trace(run,"Escalate","warning",run["diagnosis"]["reason"])
            run["status"]="needs developer"
    except Exception as exc:
        run["status"]="failed"; trace(run,"Run stopped","failed",str(exc))
        if "statuses" in run: record_failure(run["statuses"],exc)
    if run.get("diagnosis"):run["review"]=review_evidence(run,logs)
    checkpoint(run)
    return run

@app.get("/api/runs")
async def history(): return list(reversed(list(runs.values())))
@app.get("/api/runs/{ident}")
async def get_run(ident:str):
    if ident not in runs: raise HTTPException(404,"Run not found")
    return runs[ident]

class SandboxBody(BaseModel):
    files: list[str] = Field(default_factory=lambda:["tests/test_url.py"], min_length=1, max_length=11)


@app.get("/api/sandbox/status")
async def sandbox_status():
    return {**await DockerSandbox().status(), "required":os.getenv("PIPELINEMEDIC_REQUIRE_SANDBOX")=="1"}


@app.post("/api/runs/{ident}/sandbox")
async def validate_in_sandbox(ident:str, body:SandboxBody):
    run = await get_run(ident)
    if run["status"] != "awaiting approval" or not (run.get("diagnosis") or {}).get("eligible"):
        raise HTTPException(409,"Sandbox validation requires a proposal awaiting approval.")
    if run["file_path"] != "requirements.txt" or run["diagnosis"]["category"] != "Missing Python dependency":
        raise HTTPException(400,"The Docker sandbox currently validates requirements.txt dependency repairs only. Other file types need separate runtime validation.")
    try:
        if len(set(body.files)) != len(body.files): raise SandboxError("Duplicate snapshot file paths.")
        for path in body.files: source_path(path)
    except SandboxError as exc: raise HTTPException(400,str(exc))
    if sandbox_lock.locked(): raise HTTPException(409,"A sandbox validation is already running. Wait for it to finish.")
    async with sandbox_lock:
        run["sandbox"] = {"state":"running", "patch_digest":patch_digest(run), "selected_paths":body.files}
        checkpoint(run)
        source = None
        try:
            runtime = DockerSandbox()
            available = await runtime.status()
            if not available["ready"]:
                result = {"state":"unavailable", "message":available["message"], "policy":available["policy"]}
            else:
                if run["mode"] == "demo":
                    before, after, source = await prepare_sandbox(run, body.files)
                else:
                    async with Produck() as router, ProduckAppTools() as apps:
                        flow = GitHubFlow(router,tool_data,RouterError,apps,route_trace(run),lambda event: run.setdefault("provider_calls",[]).append(event))
                        await flow.check_accounts()
                        await flow.discover()
                        before, after, source = await prepare_sandbox(run, body.files, flow)
                result = await runtime.validate(before, after)
        except SandboxError as exc:
            result = {"state":"blocked", "message":redact(exc)}
        except Exception as exc:
            result = {"state":"error", "message":redact(exc)}
        except asyncio.CancelledError:
            run["sandbox"].update(state="interrupted",message="Validation was interrupted; no passing result is available.")
            checkpoint(run)
            raise
        for name in ("baseline", "patched"):
            if result.get(name) and result[name].get("log"):
                result[name]["log"] = redact(result[name]["log"])
        run["sandbox"] = {**result, "patch_digest":patch_digest(run), "source":source,
                          "checked_at":time.time(), "selected_paths":body.files, "full_ci_verified":False}
        trace(run,"Isolated Python test comparison","ok" if result["state"]=="passed" else "warning",
              result.get("message", result["state"]))
        checkpoint(run)
    return run


@app.post("/api/runs/{ident}/repair")
async def approve_repair(ident:str,body:ActionBody):
    run=await get_run(ident)
    if not body.approved: raise HTTPException(400,"Explicit approval is required.")
    if run["mode"]!="live": raise HTTPException(400,"Demo mode never writes externally.")
    async with lock:
        if run["status"]!="awaiting approval" or not run["diagnosis"]["eligible"]: raise HTTPException(409,"Run is not awaiting repair.")
        if (run.get("sandbox") or {}).get("state") == "running":
            raise HTTPException(409,"Sandbox validation is still running.")
        checked = run.get("sandbox") or {}
        if checked.get("state") not in (None,"not_run","unavailable","passed"):
            raise HTTPException(409,"Sandbox validation has not passed. Resolve the result and validate again before publication.")
        if checked.get("state") == "passed" and checked.get("patch_digest") != patch_digest(run):
            raise HTTPException(409,"The sandbox result belongs to a different patch. Validate again.")
        if os.getenv("PIPELINEMEDIC_REQUIRE_SANDBOX") == "1":
            checked = run.get("sandbox") or {}
            if checked.get("state") != "passed" or checked.get("patch_digest") != patch_digest(run):
                raise HTTPException(409,"This backend requires a passing sandbox comparison for this exact patch before publication.")
        run["status"]="publishing"
        checkpoint(run)
    # The operator supplies and approves the actual discovered write route.
    # No automatic retries of external mutations.
    ctx={"repo":run["repo"],"run_id":run["run_id"],"file_path":run["file_path"],
         "patched":run["diagnosis"]["patched"],"diff":run["diagnosis"]["diff"],
         "branch":"pipelinemedic/"+ident,"reason":run["diagnosis"]["reason"]}
    try:
        async with Produck() as router, ProduckAppTools() as apps:
            if run.get("github_evidence") and not body.code:
                flow=GitHubFlow(router,tool_data,RouterError,apps,route_trace(run),lambda event: run.setdefault("provider_calls",[]).append(event))
                await flow.check_accounts()
                await flow.discover()
                data=await flow.publish(run)
                run["pull_request"]=data
                trace(run,"Open repair PR","ok",str(data["url"]))
                run["write_receipt"]=redact(data)[:5000]
                await confirm_scope(run,flow)
                checkpoint(run)
                return run
            else:
                if not body.code: raise RouterError("Custom investigation requires a reviewed publication snippet")
                data=await execute_step(run,router,"Approved repair PR route",body.code,ctx)
            run["write_receipt"]=redact(data)[:5000]
            run["status"]="repair submitted · verify CI"
    except Exception as exc:
        unknown=getattr(exc,"ambiguous",False)
        trace(run,"Publication stopped","failed",str(exc))
        run["status"]="publication outcome unknown · inspect remote state" if unknown else "publication failed · inspect remote state"
        if "statuses" in run: set_status(run["statuses"],"publication","unknown" if unknown else "failed",str(exc))
    checkpoint(run)
    return run

async def confirm_scope(run,flow):
    """After the PR exists, prove that its commit holds the approved patch and nothing else."""
    number=run["pull_request"]["number"]
    try:
        files=await flow.confirm_repair(run)
    except Exception as exc:
        trace(run,"Verify repair scope","failed",str(exc))
        run["status"]="repair submitted · contents not verified · do not merge"
        set_status(run["statuses"],"publication","failed",f"PR #{number} is open, but its contents could not be verified: {exc}")
        return False
    trace(run,"Verify repair scope","ok","Only "+", ".join(files)+" differs from the failed commit, and it matches the approved patch")
    run["status"]="repair submitted · verify CI"
    set_status(run["statuses"],"publication","ok",f"PR #{number} holds exactly the approved change.")
    set_status(run["statuses"],"ci","pending","Not read yet. Use Check repair CI.")
    return True

@app.post("/api/runs/{ident}/verify")
async def verify_repair(ident:str):
    """Read the CI result of the repair commit. Never merges."""
    run=await get_run(ident)
    if not (run.get("pull_request") or {}).get("commit"): raise HTTPException(409,"Run has no published repair commit.")
    try:
        async with Produck() as router, ProduckAppTools() as apps:
            flow=GitHubFlow(router,tool_data,RouterError,apps,on_event=lambda event: run.setdefault("provider_calls",[]).append(event))
            await flow.check_accounts()
            await flow.discover()
            published=next(s for s in run["statuses"] if s["stage"]=="publication")
            if published["state"]!="ok" and not await confirm_scope(run,flow):
                checkpoint(run)
                return run
            run["ci"]=await flow.ci_result(run)
    except Exception as exc:
        set_status(run["statuses"],"ci","unknown",f"CI could not be read: {exc}")
        checkpoint(run)
        raise HTTPException(502,redact(exc))
    state=run["ci"]["state"]
    set_status(run["statuses"],"ci",{"passed":"ok"}.get(state,state),f"{len(run['ci']['runs'])} workflow run(s) on repair commit {run['pull_request']['commit'][:7]}: {state}.")
    if state!="pending":
        trace(run,"Repair CI","ok" if state=="passed" else "failed",", ".join(f"{r['name']} ({r['event']}): {r['conclusion']}" for r in run["ci"]["runs"]))
    run["status"]={"passed":"repair submitted · CI passed · ready for review","failed":"repair submitted · CI failed","pending":"repair submitted · CI running"}[state]
    checkpoint(run)
    return run

class PreflightBody(BaseModel):
    repo:str=Field(default="shivam62028/Quackathon-PipelineMedic",max_length=200)

@app.post("/api/produck/preflight")
async def produck_preflight(body:PreflightBody):
    body.repo=normalize_repo(body.repo)
    owner,repo=body.repo.split("/")
    statuses=new_statuses()
    report={"simulated":False,"repo":body.repo,"checks":[],"statuses":statuses,"repair_ready":False}
    set_status(statuses,"publication","not_run","This check is read-only. Nothing was written.")
    set_status(statuses,"ci","not_run","No repair has been published by this check.")
    def note(name,ok,detail): report["checks"].append({"name":name,"ok":ok,"detail":redact(detail)})
    try:
        async with Produck() as router, ProduckAppTools() as apps:
            set_status(statuses,"auth","ok","Produck accepted the API key. This does not prove GitHub access.")
            note("Hosted MCP connection",True,", ".join(router.tools))
            served={}
            flow=GitHubFlow(router,tool_data,RouterError,apps,lambda kind,via: served.update({kind:via}))
            await apps.check()
            try:
                await flow.discover()
            except Exception as exc:
                set_status(statuses,"discovery","failed",str(exc))
                note("Produck search",False,exc)
                return report
            report["routes"]=[{"operation":kind,"route":route,"auth_status":flow.auth.get(kind),"transport":flow.transport(kind)} for kind,route in ROUTES.items()]
            unlisted=[k for k in REQUIRED if k not in flow.auth]
            set_status(statuses,"discovery","failed" if unlisted else "ok","Not in Produck's catalog: "+", ".join(unlisted) if unlisted else f"Search described all {len(ROUTES)} routes.")
            note("Produck search",not unlisted,"Discovered GitHub and OSV route schemas")
            missing=authorize(statuses,flow)
            if any(flow.auth.get(k)=="connect_required" for k in APP_TOOLS):
                note("Produck app tools",apps.available,apps.problem or f"Connected GitHub account: {apps.account}")
            failures=[]
            async def read(name,action):
                try:
                    kind=await action()
                    note(name,True,"Real provider response via "+served[kind])
                except Exception as exc:
                    failures.append((name,exc)); note(name,False,exc)
            async def account():
                login=(await flow.call("account")).get("login")
                if apps.available and login!=apps.account:
                    raise flow.fail(f"Hosted routes use GitHub account {login}, but the app tools use {apps.account}. Connect the same account to both.","authorization")
                return "account"
            async def commit():
                await flow.commit_summary(body.repo,"HEAD"); return "commit"
            def simple(kind,**arguments):
                async def go():
                    await flow.call(kind,**arguments); return kind
                return go
            scope={"owner":owner,"repo":repo}
            # Without a hosted GitHub account there is no second identity to compare.
            if flow.transport("account"): await read("GitHub account match",account)
            await read("GitHub commit read",commit)
            await read("GitHub Actions read",simple("runs",params=scope,query={"per_page":1}))
            await read("GitHub repository file read",simple("file",params={**scope,"path":"requirements.txt"}))
            await read("OSV dependency advisory lookup",simple("osv",body={"package":{"name":"httpx","ecosystem":"PyPI"},"version":"0.29.0"}))
            def failed(stage): return "; ".join(f"{name}: {exc}" for name,exc in failures if getattr(exc,"stage","execution")==stage)
            if failed("authorization") and not missing: set_status(statuses,"authorization","failed",failed("authorization"))
            for stage,good in (("execution",f"{len(served)} provider reads returned real responses."),("evidence","No accepted response was cut or incomplete.")):
                if failed(stage): set_status(statuses,stage,"failed",failed(stage))
                elif served: set_status(statuses,stage,"ok",good)
            report["read_ready"]=all(c["ok"] for c in report["checks"])
            report["repair_ready"]=report["read_ready"] and not missing
            report["note"]=("No transport for: "+", ".join(missing)+"." if missing else "Every operation has a transport.")+" Read checks only; writes are not exercised here."
    except Exception as exc:
        record_failure(statuses,exc)
        note("Hosted MCP connection" if not report["checks"] else "Live check",False,exc)
    return report

@app.get("/api/produck/repositories")
async def produck_repositories():
    try:
        async with Produck() as router, ProduckAppTools() as apps:
            flow=GitHubFlow(router,tool_data,RouterError,apps)
            await flow.discover()
            return {"simulated":False,"repositories":await flow.repositories(),"limit":5}
    except Exception as exc:raise HTTPException(502,redact(exc))

@app.get("/api/produck/failed-runs")
async def produck_failed_runs(repo:str):
    repo=normalize_repo(repo)
    try:
        async with Produck() as router, ProduckAppTools() as apps:
            flow=GitHubFlow(router,tool_data,RouterError,apps)
            await flow.discover()
            return {"simulated":False,"repo":repo,"runs":await flow.failed_runs(repo),"limit":10}
    except Exception as exc:raise HTTPException(502,redact(exc))

class AuditBody(BaseModel):
    repo:str=Field(max_length=200)
    ref:str=Field(default="HEAD",min_length=1,max_length=200)

@app.post("/api/produck/dependencies")
async def produck_dependencies(body:AuditBody):
    repo=normalize_repo(body.repo)
    receipts=[]
    try:
        async with Produck() as router, ProduckAppTools() as apps:
            flow=GitHubFlow(router,tool_data,RouterError,apps,on_event=receipts.append)
            await flow.discover()
            result=await flow.audit_dependencies(repo,body.ref)
            return {"simulated":False,**result,"provider_calls":receipts}
    except Exception as exc:raise HTTPException(502,{"message":redact(exc),"provider_calls":receipts})

@app.get("/api/runs/{ident}/evidence")
async def run_evidence(ident:str):
    from fastapi.responses import JSONResponse
    run=await get_run(ident)
    # Deliberately omit raw logs, source files, account inventories and credentials.
    evidence={k:run.get(k) for k in ("id","build_id","repo","run_id","mode","status","created","pull_request","ci","sandbox","provider_calls")}
    evidence["trace"]=run["trace"]
    evidence["counts"]={"provider_operations":len(run.get("provider_calls",[])),"failed_operations":sum(e["outcome"]=="failed" for e in run.get("provider_calls",[]))}
    evidence["note"]="Observed operation attempts, including locally blocked routes; not billed credits. Internal retries may make more requests. Demo traces are simulated. Raw logs and source files are excluded."
    return JSONResponse(evidence,headers={"Content-Disposition":'attachment; filename="pipelinemedic-'+ident+'-evidence.json"'})

@app.get("/api/showcase")
async def showcase():
    return {"note":"Reference evidence from earlier repairs, not a fresh live run. Open the links to inspect current GitHub state.","repo":"shivam62028/Quackathon-PipelineMedic",
        "failed_run":"https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/52857215150",
        "repair_pr":"https://github.com/shivam62028/Quackathon-PipelineMedic/pull/4",
        "passing_run":"https://github.com/shivam62028/Quackathon-PipelineMedic/actions/runs/53067268981",
        "scope":"Missing Python dependency; one requirements.txt change. A person merged PR #4 into the demo branch after the PR checks passed."}

app.mount("/",StaticFiles(directory=ROOT/"static",html=True),name="static")

