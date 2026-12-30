"""Built-in GitHub + OSV workflow through Produck; no operator snippets."""
import base64
import json
import re
import time

ROUTES = {
    "repos": "github:get:/user/repos",
    "runs": "github:get:/repos/{owner}/{repo}/actions/runs",
    "jobs": "github:get:/repos/{owner}/{repo}/actions/runs/{run_id}/jobs",
    "logs": "github:get:/repos/{owner}/{repo}/actions/jobs/{job_id}/logs",
    "file": "github:get:/repos/{owner}/{repo}/contents/{path}",
    "commit": "github:get:/repos/{owner}/{repo}/commits/{ref}",
    "compare": "github:get:/repos/{owner}/{repo}/compare/{basehead}",
    "branch": "github:post:/repos/{owner}/{repo}/git/refs",
    "write": "github:put:/repos/{owner}/{repo}/contents/{path}",
    "pr": "github:post:/repos/{owner}/{repo}/pulls",
    "osv": "osv:post:/v1/query",
}
WRITES = ("branch", "write", "pr")

# The same operations as Produck app tools. Argument names match GitHub's REST parameters.
APP_TOOLS = {
    "runs": "GITHUB_LIST_WORKFLOW_RUNS_FOR_A_REPOSITORY",
    "jobs": "GITHUB_LIST_JOBS_FOR_A_WORKFLOW_RUN",
    "logs": "GITHUB_DOWNLOAD_JOB_LOGS_FOR_A_WORKFLOW_RUN",
    "file": "GITHUB_GET_REPOSITORY_CONTENT",
    "branch": "GITHUB_CREATE_A_REFERENCE",
    "write": "GITHUB_CREATE_OR_UPDATE_FILE_CONTENTS",
    "pr": "GITHUB_CREATE_A_PULL_REQUEST",
}


class GitHubFlow:
    def __init__(self, router, decode, error, apps=None, on_call=None, on_event=None):
        self.router, self.decode, self.error = router, decode, error
        self.apps, self.on_call = apps, on_call
        self.auth = {}
        self.on_event = on_event

    async def discover(self):
        """Ask Produck search for each route's caller-specific auth_status."""
        code = ("async () => {let out=[];for(const id of " + json.dumps(list(ROUTES.values())) +
                "){const r=await produck.getRoute(id);out.push({routeId:r.routeId,auth_status:r.auth_status,summary:r.summary});}return out;}")
        routes = self.decode(await self.router.call("search", code, retry=True))
        kinds = {route: kind for kind, route in ROUTES.items()}
        self.auth = {kinds[r["routeId"]]: r.get("auth_status") for r in routes if r.get("routeId") in kinds}
        return routes

    def transport(self, kind):
        """hosted, app or None. An undiscovered route is tried on the hosted router."""
        if self.auth.get(kind) != "connect_required":
            return "hosted"
        return "app" if kind in APP_TOOLS and self.apps and self.apps.available else None

    async def call(self, kind, params=None, body=None, query=None):
        started=time.monotonic()
        try:
            result=await self._call(kind,params,body,query)
        except Exception:
            if self.on_event:self.on_event({"operation":kind,"route":ROUTES[kind],"transport":self.transport(kind),"outcome":"failed","elapsed_ms":round((time.monotonic()-started)*1000)})
            raise
        if self.on_event:self.on_event({"operation":kind,"route":ROUTES[kind],"transport":self.transport(kind),"outcome":"ok","elapsed_ms":round((time.monotonic()-started)*1000)})
        return result

    async def repositories(self):
        data=await self.call("repos",query={"per_page":5,"sort":"updated"})
        rows=data if isinstance(data,list) else data.get("repositories",[])
        return [{"name":r["full_name"],"private":r.get("private",False)} for r in rows]

    async def failed_runs(self,repo):
        owner,name=repo.split("/")
        data=await self.call("runs",{"owner":owner,"repo":name},query={"status":"failure","per_page":10})
        return [{k:r.get(k) for k in ("id","name","head_sha","head_branch","conclusion","html_url","created_at")} for r in data.get("workflow_runs",[])]

    async def audit_dependencies(self,repo,ref):
        owner,name=repo.split("/")
        file=await self.call("file",{"owner":owner,"repo":name,"path":"requirements.txt"},query={"ref":ref})
        if not isinstance(file,dict) or file.get("encoding")!="base64" or not file.get("sha"):
            raise self.error("Dependency audit requires a complete base64 manifest and SHA")
        text=base64.b64decode(file["content"]).decode("utf-8")
        if len(text)>100_000:raise self.error("Manifest exceeds audit size limit")
        pins=list(dict.fromkeys(re.findall(r"(?m)^([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)\s*$",text)))
        results=[]
        for package,version in pins[:10]:
            check=await self.advisories(package,version)
            results.append({"package":package,"version":version,"advisory_ids":[a.get("id") for a in check["advisories"]]})
        return {"repo":repo,"ref":ref,"manifest_sha":file["sha"],"results":results,"checked":len(results),"total_pinned":len(pins),"limit":10,"note":"Exact pins only, at most 10 unique versions. Unpinned requirements and transitive dependencies are not checked. OSV reports known advisories, not malware safety."}

    async def _call(self, kind, params=None, body=None, query=None):
        via = self.transport(kind)
        if via is None:
            raise self.error(f"Produck marks {ROUTES[kind]} as connect_required for this API key, and Produck's app "
                             "tools are not available here. Install and link the Produck plugin, or ask Produck to "
                             "bind the connected GitHub account to this route.")
        if via == "app":
            data = await self._app_call(kind, {**(params or {}), **(query or {}), **(body or {})})
        else:
            data = await self._hosted_call(kind, params, body, query)
        if self.on_call:
            self.on_call(kind, "hosted execute · " + ROUTES[kind] if via == "hosted" else "Produck app tool · " + APP_TOOLS[kind])
        return data

    async def _hosted_call(self, kind, params, body, query):
        args = {"route_id": ROUTES[kind]}
        if params: args["path_params"] = params
        if body is not None: args["body"] = body
        if query: args["query"] = query
        data = self.decode(await self.router.call("execute", "async () => await produck.call(" + json.dumps(args) + ")",
                                                  retry=kind not in WRITES))
        if not isinstance(data, dict) or not isinstance(data.get("status"), int):
            raise self.error("Provider response lacks HTTP status")
        if data["status"] >= 400:
            raise self.error("Provider HTTP " + str(data["status"]))
        if data["status"] >= 300:
            raise self.error("Provider returned a redirect; log download is not supported by this router route")
        if data.get("body_truncated"):
            raise self.error("Produck truncated the provider response; refusing to act on partial data")
        return data.get("body")

    async def _app_call(self, kind, args):
        if kind == "write":
            # This tool writes to the default branch when the named branch is missing. Prove that
            # the repair branch exists and still holds the inspected file first.
            current = await self._app_call("file", {k: args[k] for k in ("owner", "repo", "path")} | {"ref": args["branch"]})
            if current.get("sha") != args["sha"]:
                raise self.error("Repair branch does not hold the inspected file; nothing was written")
        data = await self.apps.run(APP_TOOLS[kind], args)
        if not isinstance(data, dict):
            raise self.error(f"{APP_TOOLS[kind]} returned an unexpected shape")
        if kind == "file":
            data = data.get("content")
            if not isinstance(data, dict): raise self.error("Expected one repository file")
        elif kind == "logs":
            data = data.get("details")
        return data

    async def investigate(self, repo, run_id, path):
        owner, name = repo.split("/")
        scope = {"owner": owner, "repo": name}
        discovery = await self.discover()
        jobs = await self.call("jobs", {**scope, "run_id": int(run_id)})
        failed = [j for j in jobs.get("jobs", []) if j.get("conclusion") == "failure"]
        if not failed: raise self.error("No failed job found in the selected run")
        job = failed[0]
        logs = await self.call("logs", {**scope, "job_id": job["id"]})
        if isinstance(logs, dict): logs = logs.get("logs") or logs.get("content")
        if not isinstance(logs, str): raise self.error("Job logs were not returned as text")
        file = await self.call("file", {**scope, "path": path}, query={"ref": job["head_sha"]})
        if not isinstance(file, dict) or file.get("encoding") != "base64":
            raise self.error("Expected a base64 GitHub file response")
        content = base64.b64decode(file["content"], validate=False).decode("utf-8")
        if not file.get("sha"): raise self.error("Repository file SHA missing")
        advisories = []
        for package, version in re.findall(r"(?m)^([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)\s*$", content)[:5]:
            advisories.append(await self.advisories(package, version))
        return {"logs": logs, "content": content, "sha": file["sha"], "discovery": discovery, "advisories": advisories,
                "head_sha": job["head_sha"], "head_branch": job["head_branch"],
                "workflow": job.get("workflow_name"), "run_url": f"https://github.com/{repo}/actions/runs/{int(run_id)}"}

    async def advisories(self, package, version):
        """Known OSV advisories for one exact version. This is not a malware scan."""
        result = await self.call("osv", body={"package": {"name": package, "ecosystem": "PyPI"}, "version": version})
        return {"package": package, "version": version, "advisories": (result or {}).get("vulns", [])}

    async def commit_summary(self, repo, sha):
        owner, name = repo.split("/")
        data = await self.call("commit", {"owner": owner, "repo": name, "ref": sha})
        return {"sha": data["sha"], "message": data["commit"]["message"].splitlines()[0],
                "files": [f["filename"] for f in data.get("files", [])]}

    async def publish(self, run):
        owner, repo = run["repo"].split("/")
        scope = {"owner": owner, "repo": repo}
        e = run["github_evidence"]
        current = await self.call("file", {**scope, "path": run["file_path"]}, query={"ref": e["head_branch"]})
        if current.get("sha") != e["sha"]:
            raise self.error("Source file changed; inspect a fresh run before publishing")
        branch = "pipelinemedic/" + run["id"]
        title = "fix(ci): " + run["diagnosis"]["category"]
        await self.call("branch", scope, body={"ref": "refs/heads/" + branch, "sha": e["head_sha"]})
        written = await self.call("write", {**scope, "path": run["file_path"]}, body={
            "message": title, "sha": e["sha"], "branch": branch,
            "content": base64.b64encode(run["diagnosis"]["patched"].encode()).decode()})
        notes = [run["diagnosis"]["reason"]]
        if e.get("run_url"): notes.append("Failed run: " + e["run_url"])
        check = run.get("dependency_check")
        if check:
            notes.append(f"OSV lists no known advisories for {check['package']} {check['version']}. "
                         "That is an advisory lookup, not a malware scan.")
        notes.append("Prepared by PipelineMedic after explicit approval. CI verification required. No tests were edited.")
        pr = await self.call("pr", scope, body={"title": title, "head": branch, "base": e["head_branch"], "body": "\n\n".join(notes)})
        return {"url": pr.get("html_url"), "number": pr.get("number"), "branch": branch,
                "commit": (written.get("commit") or {}).get("sha")}

    async def changed_files(self, run):
        """Compare the failed commit with the repair commit; only the approved file may differ."""
        owner, repo = run["repo"].split("/")
        basehead = run["github_evidence"]["head_sha"] + "..." + run["pull_request"]["commit"]
        data = await self.call("compare", {"owner": owner, "repo": repo, "basehead": basehead})
        files = [f["filename"] for f in data.get("files", [])]
        if files != [run["file_path"]]:
            raise self.error("Repair commit changes unexpected files: " + (", ".join(files) or "none"))
        return files

    async def ci_result(self, run):
        """CI state of the repair commit. Passed requires the workflow that failed to succeed."""
        owner, repo = run["repo"].split("/")
        data = await self.call("runs", {"owner": owner, "repo": repo},
                               query={"head_sha": run["pull_request"]["commit"], "per_page": 50})
        found = [{k: r.get(k) for k in ("id", "name", "event", "status", "conclusion", "html_url")}
                 for r in data.get("workflow_runs", [])]
        done = [r for r in found if r["status"] == "completed"]
        workflow = run["github_evidence"].get("workflow")
        if any(r["conclusion"] not in ("success", "skipped", "neutral") for r in done):
            state = "failed"
        elif len(done) == len(found) and any(r["conclusion"] == "success" and workflow in (None, r["name"]) for r in done):
            state = "passed"
        else:
            state = "pending"
        return {"state": state, "runs": found}
