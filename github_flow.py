"""Built-in GitHub + OSV workflow through Produck; no operator snippets."""
import base64
import hashlib
import json
import re
import time
from file_support import pinned_dependencies, validate_text

ROUTES = {
    "account": "github:get:/user",
    "repos": "github:get:/user/repos",
    "runs": "github:get:/repos/{owner}/{repo}/actions/runs",
    "jobs": "github:get:/repos/{owner}/{repo}/actions/runs/{run_id}/jobs",
    "logs": "github:get:/repos/{owner}/{repo}/actions/jobs/{job_id}/logs",
    "file": "github:get:/repos/{owner}/{repo}/contents/{path}",
    "commit": "github:get:/repos/{owner}/{repo}/commits",
    "compare": "github:get:/repos/{owner}/{repo}/compare/{basehead}",
    "pulls": "github:get:/repos/{owner}/{repo}/pulls",
    "branch": "github:post:/repos/{owner}/{repo}/git/refs",
    "write": "github:put:/repos/{owner}/{repo}/contents/{path}",
    "pr": "github:post:/repos/{owner}/{repo}/pulls",
    "osv": "osv:post:/v1/query",
}
WRITES = ("branch", "write", "pr")
# A repair does not need these: "account" only cross-checks identities, "repos" only fills a picker.
REQUIRED = tuple(kind for kind in ROUTES if kind not in ("account", "repos"))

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

# JavaScript run inside hosted execute, so only the needed fields come back. Produck cuts a provider
# body at 50,000 characters BEFORE this runs, so projection cannot rescue a cut body: the request
# itself must be small (per_page), and body_truncated is still checked first.
PROJECT = {
    "account": "({login:b.login})",
    "repos": "(Array.isArray(b)?b:b.repositories).map(r=>({full_name:r.full_name,private:r.private}))",
    "runs": "({total_count:b.total_count,workflow_runs:b.workflow_runs.map(r=>({id:r.id,name:r.name,event:r.event,"
            "status:r.status,conclusion:r.conclusion,html_url:r.html_url,"
            "head_sha:r.head_sha,head_branch:r.head_branch,created_at:r.created_at}))})",
    "jobs": "({total_count:b.total_count,jobs:b.jobs.map(j=>({id:j.id,name:j.name,status:j.status,conclusion:j.conclusion,"
            "head_sha:j.head_sha,head_branch:j.head_branch,workflow_name:j.workflow_name}))})",
    "logs": "b",
    "file": "({sha:b.sha??null,encoding:b.encoding??null,content:b.content??null,size:b.size??null})",
    "commit": "({commits:(Array.isArray(b)?b:b.commits).map(c=>({sha:c.sha,commit:{message:c.commit.message},"
              "parents:c.parents.map(p=>({sha:p.sha}))}))})",
    "compare": "({total_commits:b.total_commits??null,behind_by:b.behind_by??null,files:b.files.map(f=>({filename:f.filename}))})",
    "pulls": "b.map(p=>({number:p.number,html_url:p.html_url,head_sha:p.head.sha}))",
    "branch": "({ref:b.ref,sha:b.object.sha})",
    "write": "({commit:{sha:b.commit.sha}})",
    "pr": "({number:b.number,html_url:b.html_url})",
    "osv": "(b && typeof b==='object' && !Array.isArray(b) && (Array.isArray(b.vulns) || !Object.keys(b).length) ? "
           "{vulns:(b.vulns||[]).map(v=>({id:v.id,summary:v.summary})),next_page_token:b.next_page_token} : null)",
}
PAGE = {"runs": 3, "jobs": 5}  # One workflow run is about 14,000 characters.
MAX_ITEMS = 100


def full_sha(value):
    return isinstance(value, str) and bool(re.fullmatch(r"[0-9a-f]{40}", value))


class GitHubFlow:
    def __init__(self, router, decode, error, apps=None, on_call=None, on_event=None):
        self.router, self.decode, self.error = router, decode, error
        self.apps, self.on_call = apps, on_call
        self.auth = {}
        self.read_overrides = set()
        self.account_matched = False
        self.on_event = on_event
        self.discovery = None

    def fail(self, message, stage="execution", ambiguous=False):
        exc = self.error(message)
        exc.stage, exc.ambiguous = stage, ambiguous
        return exc

    async def discover(self):
        """Ask Produck search for each route's caller-specific auth_status."""
        code = ("async () => {let out=[];for(const id of " + json.dumps(list(ROUTES.values())) +
                "){const r=await produck.getRoute(id);out.push({routeId:r.routeId,auth_status:r.auth_status,summary:r.summary});}return out;}")
        routes = self.decode(await self.router.call("search", code, retry=True))
        kinds = {route: kind for kind, route in ROUTES.items()}
        self.auth = {kinds[r["routeId"]]: r.get("auth_status") for r in routes if r.get("routeId") in kinds}
        self.discovery = routes
        return routes

    async def check_accounts(self):
        """Refuse to mix two GitHub accounts: hosted routes and app tools must share one."""
        if not self.apps:
            return None
        await self.apps.check()
        if not self.apps.available:
            return None
        try:
            login = (await self.call("account")).get("login")
        except Exception as exc:
            if getattr(exc, "stage", None) != "authorization": raise
            return self.apps.account  # No GitHub account on the hosted side, so nothing can conflict.
        if not login or login != self.apps.account:
            raise self.fail(f"Produck's hosted routes use GitHub account {login}, but its app tools use "
                            f"{self.apps.account}. Connect the same account to both.", "authorization")
        self.account_matched = True
        return login

    def transport(self, kind):
        """hosted, app or None. An undiscovered route is tried on the hosted router."""
        if kind not in self.read_overrides and self.auth.get(kind) != "connect_required":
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
        # Ten runs in one response would be cut, so read small pages.
        rows=await self._pages("runs",{"owner":owner,"repo":name},{"status":"failure"},"workflow_runs",limit=10)
        return [{k:r.get(k) for k in ("id","name","head_sha","head_branch","conclusion","html_url","created_at")} for r in rows]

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
            why = getattr(self.apps, "problem", None) or "No Produck app tool covers it."
            raise self.fail(f"Produck marks {ROUTES[kind]} as connect_required for this API key, and the app-tool "
                            f"transport cannot serve it. {why}", "authorization")
        if via == "app":
            data = await self._app_call(kind, {**(params or {}), **(query or {}), **(body or {})})
        else:
            started = time.monotonic()
            try:
                data = await self._hosted_call(kind, params, body, query)
                self._require_complete(kind, data)
            except self.error as exc:
                # A ready route may still return metadata instead of the file, or a
                # redirect instead of log text. Never retry a write or switch accounts.
                if (kind not in ("file", "logs") or not self.account_matched
                        or not self.apps or not self.apps.available
                        or getattr(exc, "stage", None) not in ("evidence", "redirect")):
                    raise
                if self.on_event:
                    self.on_event({"operation": kind, "route": ROUTES[kind], "transport": "hosted",
                                   "outcome": "failed", "elapsed_ms": round((time.monotonic()-started)*1000)})
                self.read_overrides.add(kind)
                return await self._call(kind, params, body, query)
        if via == "app":
            self._require_complete(kind, data)
        if self.on_call:
            self.on_call(kind, "hosted execute Â· " + ROUTES[kind] if via == "hosted" else "Produck app tool Â· " + APP_TOOLS[kind])
        return data

    def _require_complete(self, kind, data):
        """Check the evidence itself, not only the transport's own truncation flag."""
        if kind == "file":
            if not isinstance(data, dict) or data.get("encoding") != "base64" or not isinstance(data.get("content"), str):
                raise self.fail("GitHub did not return the file contents (too large, or not a file).", "evidence")
            try:
                raw = base64.b64decode("".join(data["content"].split()), validate=True)
            except ValueError as exc:
                raise self.fail("GitHub returned invalid base64 file contents", "evidence") from exc
            if hashlib.sha1(b"blob %d\0" % len(raw) + raw).hexdigest() != data.get("sha"):
                raise self.fail("File contents do not match their Git SHA; refusing to act on partial data.", "evidence")
        elif kind == "logs":
            text = (data.get("logs") or data.get("content")) if isinstance(data, dict) else data
            if not isinstance(text, str) or not text.strip():
                raise self.fail("Job logs were not returned as text", "evidence")
        elif kind == "osv":
            if (not isinstance(data, dict) or not isinstance(data.get("vulns"), list)
                    or any(not isinstance(v, dict) or not v.get("id") for v in data["vulns"])
                    or data.get("next_page_token")):
                raise self.fail("OSV returned an incomplete advisory list", "evidence")
        elif kind == "write" and not full_sha(((data or {}).get("commit") or {}).get("sha")):
            raise self.fail("The write returned no commit SHA.", "evidence", ambiguous=True)
        elif kind == "pr" and not ((data or {}).get("number") and data.get("html_url")):
            raise self.fail("The pull request response has no number or URL.", "evidence", ambiguous=True)

    async def _hosted_call(self, kind, params, body, query):
        args = {"route_id": ROUTES[kind]}
        if kind == "commit":
            # Reading a single commit includes its patches, which can exceed Produck's limit.
            # Listing one commit from the same ref returns its identity without any file content.
            params = dict(params or {})
            ref = params.pop("ref", "HEAD")
            query = {**(query or {}), "sha": ref, "per_page": 1}
        if params: args["path_params"] = params
        if body is not None: args["body"] = body
        if query: args["query"] = query
        code = ("async () => {const r=await produck.call(" + json.dumps(args) + ");const b=r.body;"
                "const out={status:r.status,body_truncated:!!r.body_truncated,body:null};"
                "if(r.status>=400){const m=b&&(b.message||b.error);out.message=(typeof m==='string'?m:JSON.stringify(m||'')).slice(0,200);}"
                "else if(r.status<300&&!r.body_truncated){out.body=" + PROJECT[kind] + ";}return out;}")
        data = self.decode(await self.router.call("execute", code, retry=kind not in WRITES))
        if not isinstance(data, dict) or not isinstance(data.get("status"), int):
            raise self.fail("Provider response lacks HTTP status", ambiguous=True)
        status = data["status"]
        if status >= 400:
            why = f": {data['message']}" if data.get("message") else ""
            raise self.fail(f"Provider HTTP {status}{why}", "authorization" if status in (401, 403) else "execution", status >= 500)
        if status >= 300:
            raise self.fail("Provider returned a redirect; log download is not supported by this router route", "redirect")
        if data.get("body_truncated"):
            raise self.fail("Produck truncated the provider response; refusing to act on partial data", "evidence", ambiguous=True)
        payload = data.get("body")
        # The hosted GitHub connector can wrap the Contents API file object
        # in a second "content" property. Both shapes must pass the same SHA check.
        if kind == "file" and isinstance(payload, dict) and isinstance(payload.get("content"), dict):
            payload = payload["content"]
        return self._one_commit(payload, ref) if kind == "commit" else payload

    def _one_commit(self, body, ref):
        """Unwrap Produck's one-commit list. commit_summary refuses anything that is not one whole commit."""
        rows = body.get("commits") if isinstance(body, dict) else body
        if not isinstance(rows, list) or len(rows) != 1:
            return body
        row = rows[0]
        if full_sha(ref) and row.get("sha") != ref:
            raise self.fail("GitHub returned a different commit; it does not match the one requested", "evidence")
        return {"sha": row.get("sha"), "message": (row.get("commit") or {}).get("message") or "",
                "parents": [p.get("sha") for p in row.get("parents") or []]}

    async def _app_call(self, kind, args):
        if kind == "write":
            # This tool writes to the default branch when the named branch is missing. Prove that
            # the repair branch exists and still holds the inspected file first.
            current = await self._app_call("file", {k: args[k] for k in ("owner", "repo", "path")} | {"ref": args["branch"]})
            if current.get("sha") != args["sha"]:
                raise self.fail("Repair branch does not hold the inspected file; nothing was written", "publication")
        data = await self.apps.run(APP_TOOLS[kind], args)
        if not isinstance(data, dict):
            raise self.fail(f"{APP_TOOLS[kind]} returned an unexpected shape", "evidence", ambiguous=True)
        if kind == "file":
            data = data.get("content")
            if not isinstance(data, dict): raise self.fail("Expected one repository file", "evidence")
        elif kind == "logs":
            data = data.get("details")
        return data

    async def _pages(self, kind, params, query, key, limit=None):
        """Every item of a list, or its first `limit` items, in pages small enough to arrive whole."""
        size, page, found = PAGE[kind], 1, []
        while True:
            try:
                data = await self.call(kind, params, query={**query, "per_page": size, "page": page})
            except Exception as exc:
                if getattr(exc, "stage", None) != "evidence" or size == 1: raise
                size, page, found = 1, 1, []
                continue
            items, total = data.get(key) or [], data.get("total_count")
            found += items
            if limit and len(found) >= limit:
                return found[:limit]
            if len(found) >= total if total is not None else len(items) < size:
                return found
            if not items or len(found) >= MAX_ITEMS:
                raise self.fail(f"Only {len(found)} of {total} {key} could be read; refusing to act on partial data", "evidence")
            page += 1

    async def investigate(self, repo, run_id, path):
        owner, name = repo.split("/")
        scope = {"owner": owner, "repo": name}
        discovery = self.discovery or await self.discover()
        jobs = await self._pages("jobs", {**scope, "run_id": int(run_id)}, {}, "jobs")
        failed = [j for j in jobs if j.get("conclusion") == "failure"]
        if not failed: raise self.fail("No failed job found in the selected run. Choose a failed run from GitHub Actions. To verify a repair, open the original investigation in Run history and check the repaired build.", "evidence")
        job = failed[0]
        logs = await self.call("logs", {**scope, "job_id": job["id"]})
        if isinstance(logs, dict): logs = logs.get("logs") or logs.get("content")
        if not isinstance(logs, str) or not logs.strip(): raise self.fail("Job logs were not returned as text", "evidence")
        try:
            file = await self.call("file", {**scope, "path": path}, query={"ref": job["head_sha"]})
        except Exception as exc:
            if re.search(r"\b404\b|not found",str(exc),re.I):
                raise self.fail(f"{path} was not found at failed commit {job['head_sha'][:12]}. A file on main may not exist on the failed run's branch. Choose a path from that commit or a matching failed run.","evidence") from exc
            raise
        if not isinstance(file, dict) or file.get("encoding") != "base64" or not isinstance(file.get("content"), str):
            raise self.fail("Expected a base64 GitHub file response", "evidence")
        try:
            content = validate_text(base64.b64decode(file["content"], validate=False).decode("utf-8"))
        except (UnicodeError,ValueError) as exc:
            raise self.fail(str(exc) if not isinstance(exc,UnicodeError) else 'Selected file is not UTF-8 text.', 'evidence') from exc
        if not file.get("sha"): raise self.fail("Repository file SHA missing", "evidence")
        advisories = []
        for package, version in pinned_dependencies(path,content)[:5]:
            advisories.append(await self.advisories(package, version))
        return {"logs": logs, "content": content, "sha": file["sha"], "discovery": discovery, "advisories": advisories,
                "head_sha": job["head_sha"], "head_branch": job["head_branch"],
                "workflow": job.get("workflow_name"), "run_url": f"https://github.com/{repo}/actions/runs/{int(run_id)}"}

    async def advisories(self, package, version):
        """Known OSV advisories for one exact version. This is not a malware scan."""
        result = await self.call("osv", body={"package": {"name": package, "ecosystem": "PyPI"}, "version": version})
        if not isinstance(result, dict) or result.get("next_page_token"):
            raise self.fail(f"OSV returned an incomplete advisory list for {package} {version}", "evidence")
        return {"package": package, "version": version, "advisories": result.get("vulns") or []}

    async def commit_summary(self, repo, ref):
        """Identity, first message line and parents of one commit. File changes are checked separately."""
        owner, name = repo.split("/")
        data = await self.call("commit", {"owner": owner, "repo": name, "ref": ref})
        if not isinstance(data, dict) or not full_sha(data.get("sha")):
            raise self.fail("Expected exactly one commit with a full SHA", "evidence")
        return {"sha": data["sha"], "message": data["message"].split("\n")[0], "parents": data["parents"]}

    async def _write_once(self, label, branch, action, confirm):
        """Send a write once. If its response is lost, read GitHub to learn what happened; never repeat it."""
        try:
            return await action
        except Exception as exc:
            if not getattr(exc, "ambiguous", False): raise
            try:
                settled = await confirm()
            except Exception:
                settled = None
            if settled: return settled
            raise self.fail(f"Outcome unknown: {label} was sent, but no usable response came back ({exc}) and GitHub does not "
                            f"confirm it. Inspect branch {branch} before trying again.", "publication", ambiguous=True) from exc

    async def check_source(self, run):
        owner, repo = run["repo"].split("/")
        scope = {"owner": owner, "repo": repo}
        e = run["github_evidence"]
        current = await self.call("file", {**scope, "path": run["file_path"]}, query={"ref": e["head_branch"]})
        if current.get("sha") != e["sha"]:
            patch = (run.get("diagnosis") or {}).get("patched")
            applied = (isinstance(patch, str) and isinstance(current.get("content"), str)
                       and base64.b64decode(current["content"]) == patch.encode())
            target = f"{run['file_path']} on {e['head_branch']}"
            message = (f"{target} already matches this patch. Check the latest build in GitHub Actions."
                       if applied else f"{target} changed after this run. Select a newer failed run on that branch.")
            exc = self.fail(message + " No branch or pull request was created.", "publication")
            exc.source_state = "patch already applied" if applied else "source changed"
            raise exc

    async def publish(self, run):
        await self.check_source(run)
        owner, repo = run["repo"].split("/")
        scope = {"owner": owner, "repo": repo}
        e = run["github_evidence"]
        branch = "pipelinemedic/" + run["id"]
        title = "fix(ci): " + run["diagnosis"]["category"]

        async def branch_exists():
            head = await self.commit_summary(run["repo"], branch)
            return head["sha"] == e["head_sha"] and head

        async def file_written():
            head = await self.commit_summary(run["repo"], branch)
            if head["parents"] != [e["head_sha"]]: return None
            return await self._holds_patch(run, head["sha"]) and {"commit": {"sha": head["sha"]}}

        async def pr_open():
            found = await self.call("pulls", scope, query={"head": f"{owner}:{branch}", "state": "all", "per_page": 1})
            return found and found[0]["head_sha"] == commit and found[0]

        await self._write_once("creating the branch", branch, self.call(
            "branch", scope, body={"ref": "refs/heads/" + branch, "sha": e["head_sha"]}), branch_exists)
        written = await self._write_once("the commit", branch, self.call("write", {**scope, "path": run["file_path"]}, body={
            "message": title, "sha": e["sha"], "branch": branch,
            "content": base64.b64encode(run["diagnosis"]["patched"].encode()).decode()}), file_written)
        commit = (written.get("commit") or {}).get("sha")
        notes = [run["diagnosis"]["reason"]]
        if e.get("run_url"): notes.append("Failed run: " + e["run_url"])
        check = run.get("dependency_check")
        if check:
            notes.append(f"OSV lists no known advisories for {check['package']} {check['version']}. "
                         "That is an advisory lookup, not a malware scan.")
        notes.append("Prepared by PipelineMedic after explicit approval. CI verification required. No tests were edited.")
        pr = await self._write_once("opening the pull request", branch, self.call("pr", scope, body={
            "title": title, "head": branch, "base": e["head_branch"], "body": "\n\n".join(notes)}), pr_open)
        return {"url": pr.get("html_url"), "number": pr.get("number"), "branch": branch, "commit": commit}

    async def _holds_patch(self, run, commit):
        owner, repo = run["repo"].split("/")
        file = await self.call("file", {"owner": owner, "repo": repo, "path": run["file_path"]}, query={"ref": commit})
        return base64.b64decode(file.get("content") or "") == run["diagnosis"]["patched"].encode()

    async def changed_files(self, run):
        """Compare the failed commit with the repair commit; only the approved file may differ."""
        owner, repo = run["repo"].split("/")
        basehead = run["github_evidence"]["head_sha"] + "..." + run["pull_request"]["commit"]
        data = await self.call("compare", {"owner": owner, "repo": repo, "basehead": basehead})
        files = [f["filename"] for f in data.get("files", [])]
        if files != [run["file_path"]]:
            raise self.fail("Repair commit changes unexpected files: " + (", ".join(files) or "none"), "publication")
        if data.get("total_commits") != 1 or data.get("behind_by", 0) != 0:
            raise self.fail("Repair branch is not exactly one commit on top of the failed commit", "publication")
        return files

    async def confirm_repair(self, run):
        """The published commit must contain the approved patch and nothing else."""
        files = await self.changed_files(run)
        if not await self._holds_patch(run, run["pull_request"]["commit"]):
            raise self.fail("The published file differs from the approved patch", "publication")
        return files

    async def ci_result(self, run):
        """CI state of the repair commit. Passed requires the workflow that failed to succeed."""
        owner, repo = run["repo"].split("/")
        raw = await self._pages("runs", {"owner": owner, "repo": repo}, {"head_sha": run["pull_request"]["commit"]}, "workflow_runs")
        if any(r.get("head_sha") != run["pull_request"]["commit"] for r in raw):
            raise self.fail("GitHub returned workflows without the expected repair commit SHA", "evidence")
        found = [{k: r.get(k) for k in ("id", "name", "event", "status", "conclusion", "html_url")} for r in raw]
        done = [r for r in found if r["status"] == "completed"]
        workflow = run["github_evidence"].get("workflow")
        if any(r["conclusion"] not in ("success", "skipped", "neutral") for r in done):
            state = "failed"
        elif len(done) == len(found) and any(r["conclusion"] == "success" and workflow and workflow == r["name"] for r in done):
            state = "passed"
        else:
            state = "pending"
        return {"state": state, "runs": found}
