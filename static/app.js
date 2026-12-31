const $=id=>document.getElementById(id);let mode='demo',current=null;
try{localStorage.removeItem('pm-routes')}catch{} // Route snippets are no longer used.
$('searchCode').value = 'async () => ({github: await produck.search("Actions workflow logs repository contents",{provider:"github",limit:3}),osv: await produck.search("package version vulnerabilities",{provider:"osv",limit:3})})';
const el=(tag,txt,cls)=>{const e=document.createElement(tag);e.textContent=txt;if(cls)e.className=cls;return e};
function toast(t){$('toast').textContent=t;$('toast').style.display='block';setTimeout(()=>$('toast').style.display='none',4500)}
const STATES={ok:'OK',failed:'Failed',unknown:'Unknown',pending:'Waiting',not_run:'Not checked'};
function statusList(rows){const list=el('ul','','statuses');for(const s of rows){const item=el('li','','status-'+s.state);item.append(el('b',s.label),el('span',STATES[s.state]||s.state,'status-state'),el('small',s.detail));list.append(item)}return list}
async function api(path,body){
 let r;try{r=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})}
 catch(e){$('connection').textContent='Backend unreachable';throw Error('Cannot reach the PipelineMedic backend. Start the server on port 8067, then reload http://127.0.0.1:8067.');}
 const raw=await r.text();let data;try{data=JSON.parse(raw)}catch{throw Error('Backend returned an unexpected response (HTTP '+r.status+'). Open the app through http://127.0.0.1:8067.');}
 if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:(data.detail?.message||JSON.stringify(data.detail)));return data;
}

function tab(name){
 const headings={overview:['Repair console','Get your builds back on track.','Find the cause. Review the fix. Ship with confidence.'],routes:['Integrations','One connection. A clearer picture.','Connect Produck and verify the services behind your repairs.'],history:['Run history','Every investigation, in one place.','Revisit evidence, proposed patches, and publication results.']};
 const h=headings[name];if(h){$('breadcrumb').textContent=h[0];$('pageTitle').textContent=h[1];$('pageDescription').textContent=h[2];}
document.querySelectorAll('.tab').forEach(e=>e.hidden=e.id!==name);document.querySelectorAll('.navitem').forEach(e=>e.classList.toggle('active',e.dataset.tab===name));document.querySelectorAll('.navitem').forEach(e=>e.setAttribute('aria-current',e.dataset.tab===name?'page':'false'));if(name==='history')refresh()}
document.querySelectorAll('[data-tab]').forEach(e=>e.onclick=()=>tab(e.dataset.tab));document.querySelectorAll('[data-go]').forEach(e=>e.onclick=()=>tab(e.dataset.go));
document.querySelectorAll('.mode').forEach(e=>e.onclick=()=>{mode=e.dataset.mode;document.querySelectorAll('.mode').forEach(n=>n.classList.toggle('selected',n===e));$('liveDetails').hidden=mode!=='live';$('demoOptions').hidden=mode!=='demo';$('modeStat').textContent=mode==='live'?'Live':'Demo';$('modeNotice').textContent=mode==='demo'?'Simulation mode. Uses sample logs; no external API calls.':'Live mode discovers GitHub and OSV routes through Produck.';if(mode==='live'&&$('repo').value==='demo/python-api')$('repo').value='';});
function render(run){current=run;$('runBadge').textContent=run.mode.toUpperCase()+' · '+run.status.toUpperCase();let t=$('trace');t.className='timeline';t.replaceChildren();if(run.statuses)t.append(statusList(run.statuses));for(const s of run.trace){let row=el('div','', 'step '+s.status),bullet=el('div',s.status==='failed'?'×':s.status==='ok'?'✓':'•','bullet'),info=el('div','');info.append(el('b',s.stage),el('small',s.detail));row.append(bullet,info,el('div',s.elapsed_ms==null?s.time:s.elapsed_ms+' ms','time'));t.append(row)}
 const d=$('diagnosis');d.className='';d.replaceChildren();$('diagTag').textContent=run.diagnosis?.eligible?'PATCH READY':'NO PATCH';if(run.diagnosis){d.append(el('h3',run.diagnosis.category),el('p',run.diagnosis.reason,'muted'));if(run.diagnosis.diff){const p=el('pre','','code');run.diagnosis.diff.split('\n').forEach(l=>p.append(el('span',l,'diffline '+(l.startsWith('+')?'plus':l.startsWith('-')?'minus':''))));d.append(p)}}
 if(run.logs){const details=document.createElement('details');details.append(el('summary','View CI log evidence'),el('pre',run.logs,'code'));d.append(details)}
 if(run.discovery_evidence){d.append(el('h3','Search evidence'),el('pre',run.discovery_evidence,'code'))} if(run.second_service_evidence){d.append(el('h3','Additional service evidence'),el('pre',run.second_service_evidence,'code'))}
 let a=$('approval');a.replaceChildren();if(run.mode!=='live'){a.append(el('div','Demo only. No external writes performed.','notice'));return}
 if(run.status==='awaiting approval'){
  a.append(el('div','Static validation passed. Actual CI tests must still run after publication.','notice'));
  const check=document.createElement('input');check.type='checkbox';check.id='ack';
  const lab=el('label','I reviewed the diff and authorize one isolated repair branch, commit and pull request.');lab.htmlFor='ack';
  const c=el('div','','check');c.append(check,lab);a.append(c);
  const b=el('button','Open repair PR','primary');
  b.onclick=async()=>{if(!check.checked)return toast('Review the diff and check approval first.');b.disabled=true;try{render(await api('/api/runs/'+run.id+'/repair',{approved:true}));refresh()}catch(e){toast(e.message);b.disabled=false}};
  a.append(b);
 }
 else a.append(el('div',run.status,'notice'));if(run.pull_request?.commit){
  const pr=el('a','Repair PR #'+run.pull_request.number);pr.href=run.pull_request.url;pr.target='_blank';pr.rel='noopener noreferrer';a.append(pr);
  const v=el('button','Check repair CI','secondary');v.onclick=async()=>{v.disabled=true;try{render(await api('/api/runs/'+run.id+'/verify',{}));refresh()}catch(e){toast(e.message);v.disabled=false}};a.append(v);
  for(const r of run.ci?.runs||[]){const l=el('a',r.name+' ('+r.event+'): '+(r.conclusion||r.status),'notice');l.href=r.html_url;l.target='_blank';l.rel='noopener noreferrer';a.append(l)}
 }
 if(run.write_receipt)a.append(el('pre',run.write_receipt,'code'));
}
$('scenario').onchange=()=>{$('path').value=$('scenario').value==='dependency'?'requirements.txt':'.github/workflows/ci.yml'};
$('runForm').onsubmit=async e=>{e.preventDefault();const b=$('start');b.disabled=true;b.textContent='Investigating…';try{render(await api('/api/runs',{mode,scenario:$('scenario').value,simulate_recovery:$('simulateRecovery').checked,repo:$('repo').value,run_id:$('runid').value,file_path:$('path').value}));await refresh()}catch(err){toast(err.message)}finally{b.disabled=false;b.textContent='▶ Inspect failure'}};
$('checkTools').onclick=async()=>{try{$('toolsOutput').textContent='Connecting…';let r=await api('/api/tools');$('toolsOutput').textContent=JSON.stringify(r,null,2);$('connection').textContent='Produck tools listed · GitHub access not checked'}catch(e){$('toolsOutput').textContent=e.message;toast(e.message)}};
$('discover').onclick=async()=>{try{$('discoverOutput').textContent='Searching…';let r=await api('/api/discover',{code:$('searchCode').value});$('discoverOutput').textContent=r.result}catch(e){$('discoverOutput').textContent=e.message}};
async function refresh(){try{const list=await api('/api/runs');$('total').textContent=list.length;$('proposals').textContent=list.filter(r=>r.diagnosis?.eligible).length;$('submitted').textContent=list.filter(r=>r.status.startsWith('repair submitted')).length;const visible=list.filter(r=>!$('historyFilter')?.value||r.mode===$('historyFilter').value);const h=$('historyList');h.replaceChildren();h.className=visible.length?'':'empty';if(!visible.length)h.textContent='No investigations in this view.';visible.forEach(r=>{const b=el('button','','historybtn');let l=el('div',r.repo+' #'+r.run_id);l.append(el('small',' · '+r.mode+' · '+r.id));b.append(l,el('span',r.status));b.onclick=()=>{render(r);tab('overview')};h.append(b)})}catch(e){toast(e.message)}}
$('refresh').onclick=refresh;api('/api/status').then(r=>{$('connection').textContent=r.key_configured?(r.key_matches_user_environment===false?'API key differs from your Windows setting · restart':'API key loaded · GitHub access not checked'):(r.restart_needed?'API key saved but not loaded · restart with Start-PipelineMedic.cmd':'Demo ready · API key missing')}).catch(e=>toast(e.message));refresh();


// Produck account setup and real service checks; credentials remain server-side.
const setup=el('article','','panel integration-setup');
setup.append(el('h2','Produck integration'),el('p','Manage your API key and GitHub connection in Produck, then check the services used by PipelineMedic.','muted'));
const links=el('div','','modes');
for(const [label,url] of [['Dashboard','https://agentic.tryproduck.com/dashboard'],['API keys','https://agentic.tryproduck.com/dashboard/api-keys'],['Connections','https://agentic.tryproduck.com/dashboard/connections'],['Usage','https://agentic.tryproduck.com/dashboard/usage']]){
 const link=el('a',label,'secondary');link.href=url;link.target='_blank';link.rel='noopener noreferrer';links.append(link);
}
const verify=el('button','Check live Produck integration','primary');const receipts=el('div','No service checks run yet.','notice');
verify.onclick=async()=>{
 verify.disabled=true;receipts.textContent='Calling hosted MCP search and real GitHub / OSV APIs...';
 try{
  const repo=$('repo').value.startsWith('demo/')||!$('repo').value?'shivam62028/Quackathon-PipelineMedic':$('repo').value;
  const r=await api('/api/produck/preflight',{repo});receipts.replaceChildren(el('p','LIVE CHECK — '+r.repo),statusList(r.statuses));
  for(const c of r.checks)receipts.append(el('p',(c.ok?'PASS: ':'FAILED: ')+c.name+' — '+c.detail));
  receipts.append(el('p',r.note||'Resolve the connection error and retry.'));
  const bad=r.statuses.find(s=>s.state==='failed');$('connection').textContent=r.repair_ready?'Read checks passed · writes not tested':'Needs attention: '+(bad?bad.label:'see checks');
 }catch(e){receipts.replaceChildren(statusList([{label:'Backend',state:'failed',detail:e.message}]))}finally{verify.disabled=false}
};
setup.append(links,verify,receipts);$('routes').prepend(setup);
const shortcut=el('button','Check Produck connection','secondary');shortcut.type='button';shortcut.onclick=()=>tab('routes');$('liveDetails').prepend(shortcut);

// Live selections are fetched through Produck only when requested.
const liveCatalog=el('div','','live-catalog');
const repoLoad=el('button','Load GitHub repositories','secondary');repoLoad.type='button';
const repoPick=document.createElement('select');repoPick.setAttribute('aria-label','Repositories available through Produck');repoPick.hidden=true;
const runsLoad=el('button','Find failed workflow runs','secondary');runsLoad.type='button';
const runPick=document.createElement('select');runPick.setAttribute('aria-label','Failed workflow run');runPick.hidden=true;
const catalogStatus=el('p','Uses live Produck calls. Lists up to 5 repositories and 10 failed runs.','muted');
repoLoad.onclick=async()=>{repoLoad.disabled=true;try{const r=await api('/api/produck/repositories');repoPick.replaceChildren(new Option('Choose a repository',''));for(const item of r.repositories)repoPick.add(new Option(item.name,item.name));repoPick.hidden=false;catalogStatus.textContent=r.repositories.length+' repositories received through Produck.';}catch(e){catalogStatus.textContent=e.message}finally{repoLoad.disabled=false}};
repoPick.onchange=()=>{if(repoPick.value){$('repo').value=repoPick.value;runPick.hidden=true;}};
runsLoad.onclick=async()=>{runsLoad.disabled=true;try{const r=await api('/api/produck/failed-runs?repo='+encodeURIComponent($('repo').value));runPick.replaceChildren(new Option('Choose a failed run',''));for(const item of r.runs)runPick.add(new Option((item.name||'Workflow')+' #'+item.id+' / '+item.head_branch,item.id));runPick.hidden=!r.runs.length;catalogStatus.textContent=r.runs.length?r.runs.length+' failed runs received through Produck.':'No failed runs found in this query.';}catch(e){catalogStatus.textContent=e.message}finally{runsLoad.disabled=false}};
runPick.onchange=()=>{if(runPick.value)$('runid').value=runPick.value};
liveCatalog.append(repoLoad,repoPick,runsLoad,runPick,catalogStatus);$('liveDetails').append(liveCatalog);

const auditPanel=el('article','','panel routepanel');auditPanel.append(el('h2','Dependency advisory audit'),el('p','Read requirements.txt from GitHub through Produck and check up to 10 exact package versions with OSV.','muted'));
const auditRepo=document.createElement('input');auditRepo.value='shivam62028/Quackathon-PipelineMedic';auditRepo.setAttribute('aria-label','Repository to audit');
const auditButton=el('button','Audit pinned dependencies','primary');
const auditOutput=el('div','An audit runs only when requested. No background polling.','notice');
auditButton.onclick=async()=>{auditButton.disabled=true;auditOutput.textContent='Discovering routes and checking dependencies through Produck...';try{const r=await api('/api/produck/dependencies',{repo:auditRepo.value});auditOutput.replaceChildren(el('p',r.checked+' exact package versions checked from manifest '+r.manifest_sha.slice(0,10)));for(const item of r.results)auditOutput.append(el('p',item.package+' '+item.version+': '+(item.advisory_ids.length?item.advisory_ids.join(', '):'No known advisories returned')));auditOutput.append(el('p',r.note));}catch(e){auditOutput.textContent=e.message}finally{auditButton.disabled=false}};
auditPanel.append(auditRepo,auditButton,auditOutput);setup.after(auditPanel);

const evidencePanel=el('article','','panel routepanel');evidencePanel.append(el('h2','Produck execution evidence'));const evidenceBody=el('div','Select an investigation to see provider operations.','notice');evidencePanel.append(evidenceBody);$('overview').append(evidencePanel);
const renderOriginal=render;
render=function(run){renderOriginal(run);evidenceBody.replaceChildren();const calls=run.provider_calls||[];evidenceBody.append(el('p',run.mode==='demo'?'Simulation: no live API operations.':calls.length+' recorded provider operation attempts (including blocked routes). These are not billed-credit counts.'));for(const call of calls)evidenceBody.append(el('p',call.operation+' / '+(call.transport||'unavailable')+' / '+call.outcome+' / '+call.elapsed_ms+' ms'));const download=el('a','Download investigation evidence','secondary');download.href='/api/runs/'+encodeURIComponent(run.id)+'/evidence';download.download='pipelinemedic-'+run.id+'-evidence.json';evidenceBody.append(download)};

// Persisted history and reference evidence never manufacture a successful run.
const historyFilter=document.createElement('select');historyFilter.id='historyFilter';historyFilter.setAttribute('aria-label','Filter investigation history');
for(const [label,value] of [['All investigations',''],['Live only','live'],['Simulations only','demo']])historyFilter.add(new Option(label,value));
historyFilter.onchange=refresh;$('historyList').before(historyFilter);

const reviewPanel=el('article','','panel review-evidence');
reviewPanel.append(el('h2','Evidence for your review'));
const reviewBody=el('div','Investigate a failure to see the supporting log lines and patch scope.','muted');
reviewPanel.append(reviewBody);evidencePanel.before(reviewPanel);
const renderWithOperations=render;
render=function(run){
 renderWithOperations(run);reviewBody.replaceChildren();
 const review=run.review;
 if(!review){reviewBody.append(el('p','This older investigation has no structured review summary. Inspect its original logs and diff.','muted'));return;}
 const summary=el('div','','review-summary');
 summary.append(el('span',run.mode==='demo'?'SIMULATED EVIDENCE':'LIVE LOG EVIDENCE','tag'),el('span',review.scope.files+' proposed file change(s)','tag'),el('span','Test source unchanged','tag'));
 reviewBody.append(summary,el('h3','Why this fix?'),el('p',run.diagnosis?.reason||'No supported repair matched.'));
 for(const cite of review.evidence){const block=el('div','','log-citation');block.append(el('small',review.source+' / line '+cite.line));const code=el('pre','','code');code.append(el('mark',cite.text));block.append(code);reviewBody.append(block);}
 if(!review.evidence.length)reviewBody.append(el('p','No supported error signature was found. Escalate to a developer.','notice'));
 reviewBody.append(el('p','Target: '+review.scope.file,'muted'));
 const check=review.dependency;
 if(check){const ids=(check.advisories||[]).map(a=>a.id||'Unidentified advisory');reviewBody.append(el('h3','Proposed dependency: '+check.package+' '+check.version),el('p',ids.length?'Blocked by known advisories: '+ids.join(', '):'OSV returned no known advisories for this exact version.','notice'));}
 else reviewBody.append(el('p',run.mode==='demo'?'OSV is not called in simulation mode.':'No proposed dependency advisory result is available.','muted'));
 reviewBody.append(el('h3','Verification boundary'),el('p',review.validation,'muted'),el('p',run.mode==='demo'?'CI: simulated; no real build ran.':'CI: '+(run.ci?.state||'not verified for the repair commit')+'.','notice'),el('p',review.uncertainty,'muted'));
 if(review.related_verified_repairs.length){reviewBody.append(el('h3','Previously verified repairs of this type'),el('p','Historical context only. This patch still needs its own review and CI.','muted'));for(const prior of review.related_verified_repairs){const b=el('button',prior.repo+' / '+prior.id,'secondary');b.onclick=async()=>{try{render(await api('/api/runs/'+encodeURIComponent(prior.id)))}catch(e){toast(e.message)}};reviewBody.append(b);}}
};

const showcasePanel=el('article','','panel routepanel');showcasePanel.append(el('h2','Recorded live repair evidence'));
const showcaseBody=el('div','Loading reference links...','muted');showcasePanel.append(showcaseBody);$('history').append(showcasePanel);
api('/api/showcase').then(data=>{showcaseBody.replaceChildren(el('p',data.note),el('p',data.scope));const links=el('div','','showcase-links');for(const [label,key] of [['1. Failed build','failed_run'],['2. Repair PR #3','repair_pr'],['3. Repaired CI','passing_run']]){const link=el('a',label,'secondary');link.href=data[key];link.target='_blank';link.rel='noopener noreferrer';links.append(link);}showcaseBody.append(links);}).catch(()=>{showcaseBody.textContent='Restart the backend to load recorded reference links. The README also contains this evidence.';});
