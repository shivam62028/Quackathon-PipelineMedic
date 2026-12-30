"""Built-in GitHub + OSV workflow through Produck; no operator snippets."""
import base64
import json
import re

ROUTES = {
 "runs":"github:get:/repos/{owner}/{repo}/actions/runs",
 "jobs":"github:get:/repos/{owner}/{repo}/actions/runs/{run_id}/jobs",
 "logs":"github:get:/repos/{owner}/{repo}/actions/jobs/{job_id}/logs",
 "file":"github:get:/repos/{owner}/{repo}/contents/{path}",
 "branch":"github:post:/repos/{owner}/{repo}/git/refs",
 "write":"github:put:/repos/{owner}/{repo}/contents/{path}",
 "pr":"github:post:/repos/{owner}/{repo}/pulls",
 "osv":"osv:post:/v1/query",
}

class GitHubFlow:
 def __init__(self,router,decode,error):
  self.router,self.decode,self.error=router,decode,error
 async def discover(self):
  code="async () => {let out=[];for(const id of "+json.dumps(list(ROUTES.values()))+"){const r=await produck.getRoute(id);out.push({routeId:r.routeId,auth_status:r.auth_status,summary:r.summary});}return out;}"
  return self.decode(await self.router.call("search",code,retry=True))
 async def call(self,kind,params=None,body=None,query=None):
  args={"route_id":ROUTES[kind]}
  if params:args["path_params"]=params
  if body is not None:args["body"]=body
  if query:args["query"]=query
  data=self.decode(await self.router.call("execute","async () => await produck.call("+json.dumps(args)+")",retry=kind not in ("branch","write","pr")))
  if not isinstance(data,dict) or not isinstance(data.get("status"),int):raise self.error("Provider response lacks HTTP status")
  if data["status"]>=400:raise self.error("Provider HTTP "+str(data["status"]))
  if data["status"]>=300:raise self.error("Provider returned a redirect; log download is not supported by this router route")
  return data.get("body")
 async def investigate(self,repo,run_id,path):
  owner,name=repo.split("/");scope={"owner":owner,"repo":name}
  discovery=await self.discover()
  jobs=await self.call("jobs",{**scope,"run_id":int(run_id)})
  failed=[j for j in jobs.get("jobs",[]) if j.get("conclusion")=="failure"]
  if not failed:raise self.error("No failed job found in the selected run")
  logs=await self.call("logs",{**scope,"job_id":failed[0]["id"]})
  if isinstance(logs,dict):logs=logs.get("logs") or logs.get("content")
  if not isinstance(logs,str):raise self.error("Job logs were not returned as text")
  file=await self.call("file",{**scope,"path":path},query={"ref":failed[0]["head_sha"]})
  if not isinstance(file,dict) or file.get("encoding")!="base64":raise self.error("Expected a base64 GitHub file response")
  content=base64.b64decode(file["content"],validate=False).decode("utf-8")
  if not file.get("sha"):raise self.error("Repository file SHA missing")
  advisories=[]
  for package,version in re.findall(r"(?m)^([A-Za-z0-9_.-]+)==([A-Za-z0-9_.+-]+)\s*$",content):
   if len(advisories)>=5:break
   result=await self.call("osv",body={"package":{"name":package,"ecosystem":"PyPI"},"version":version})
   advisories.append({"package":package,"version":version,"advisories":result.get("vulns",[])})
  if not advisories:raise self.error("Live multi-service check needs at least one pinned Python dependency for an OSV query")
  return {"logs":logs,"content":content,"sha":file["sha"],"discovery":discovery,"advisories":advisories,"head_sha":failed[0]["head_sha"],"head_branch":failed[0]["head_branch"]}
 async def publish(self,run):
  owner,repo=run["repo"].split("/");scope={"owner":owner,"repo":repo};e=run["github_evidence"]
  current=await self.call("file",{**scope,"path":run["file_path"]},query={"ref":e["head_branch"]})
  if current.get("sha")!=e["sha"]:raise self.error("Source file changed; inspect a fresh run before publishing")
  branch="pipelinemedic/"+run["id"]
  await self.call("branch",scope,body={"ref":"refs/heads/"+branch,"sha":e["head_sha"]})
  await self.call("write",{**scope,"path":run["file_path"]},body={"message":"fix(ci): "+run["diagnosis"]["category"],"sha":e["sha"],"branch":branch,"content":base64.b64encode(run["diagnosis"]["patched"].encode()).decode()})
  pr=await self.call("pr",scope,body={"title":"fix(ci): "+run["diagnosis"]["category"],"head":branch,"base":e["head_branch"],"body":run["diagnosis"]["reason"]+"\n\nPrepared by PipelineMedic after explicit approval. CI verification required. No tests were edited."})
  return {"url":pr.get("html_url"),"number":pr.get("number"),"branch":branch}
