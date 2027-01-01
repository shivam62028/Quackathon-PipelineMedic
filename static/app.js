const $=id=>document.getElementById(id);let mode='demo',current=null,investigating=false,backendStatus=null;
let liveValues={repo:'',runid:'',path:'requirements.txt'};
let expandedFilesReady=false;
let demoExamples={dependency:{path:'requirements.txt',help:'Add an allowlisted missing package to the sample dependency list.'},npm:{path:'.github/workflows/ci.yml',help:'Correct the sample npm command.'},pytest:{path:'.github/workflows/ci.yml',help:'Correct the sample pytest entrypoint.'}};
const demoExample=()=>demoExamples[$('scenario').value]||demoExamples.dependency;
try{localStorage.removeItem('pm-routes')}catch{} // Route snippets are no longer used.
$('searchCode').value = 'async () => ({github: await produck.search("Actions workflow logs repository contents",{provider:"github",limit:3}),osv: await produck.search("package version vulnerabilities",{provider:"osv",limit:3})})';
const el=(tag,txt,cls)=>{const e=document.createElement(tag);e.textContent=txt;if(cls)e.className=cls;return e};
function toast(t){$('toast').textContent=t;$('toast').style.display='block';setTimeout(()=>$('toast').style.display='none',4500)}
const STATES={ok:'OK',failed:'Failed',unknown:'Unknown',pending:'Waiting',not_run:'Not checked'};
function statusList(rows){const list=el('ul','','statuses');for(const s of rows){const item=el('li','','status-'+s.state);item.append(el('b',s.label),el('span',STATES[s.state]||s.state,'status-state'),el('small',s.detail));list.append(item)}return list}
async function api(path,body){
 let r;try{r=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})}
 catch(e){backendStatus=null;$('connection').textContent='Backend unreachable';throw Error('Cannot reach the PipelineMedic backend. Start the server on port 8067, then reload http://127.0.0.1:8067.');}
 const raw=await r.text();let data;try{data=JSON.parse(raw)}catch{throw Error('Backend returned an unexpected response (HTTP '+r.status+'). Open the app through http://127.0.0.1:8067.');}
 if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:(data.detail?.message||JSON.stringify(data.detail)));return data;
}

function tab(name){
 const headings={overview:['Start here','Understand a failed build.\nReview a focused fix.','PipelineMedic reads build errors, proposes a small code change, and prepares a pull request for your approval.'],routes:['Connect services','Connect GitHub for real build repairs.','Produck provides the connection between PipelineMedic, GitHub and dependency advisory checks.'],history:['History & real results','Inspect the evidence behind a repair.','Start with the recorded GitHub example, or revisit an investigation saved on this computer.']};
 window.scrollTo(0,0);
 const h=headings[name];if(h){$('breadcrumb').textContent=h[0];$('pageTitle').textContent=h[1];$('pageDescription').textContent=h[2];}
document.querySelectorAll('.tab').forEach(e=>e.hidden=e.id!==name);document.querySelectorAll('.navitem').forEach(e=>e.classList.toggle('active',e.dataset.tab===name));document.querySelectorAll('.navitem').forEach(e=>e.setAttribute('aria-current',e.dataset.tab===name?'page':'false'));if(name==='history')refresh()}
document.querySelectorAll('[data-tab]').forEach(e=>e.onclick=()=>tab(e.dataset.tab));document.querySelectorAll('[data-go]').forEach(e=>e.onclick=()=>tab(e.dataset.go));
function connectionLabel(){
 if(!backendStatus)return;
 $('connection').textContent=mode==='demo'?'Demo ready · No account needed':backendStatus.key_configured?(backendStatus.key_matches_user_environment===false?'Saved key changed · Restart backend':'API key loaded · Check service access'):(backendStatus.restart_needed?'Key saved · Restart backend':'Live setup needed · Connect services');
}
function selectMode(next){
 if(investigating)return;
 const changed=next!==mode;
 if(mode==='live'&&next!=='live')liveValues={repo:$('repo').value,runid:$('runid').value,path:$('path').value};
 if(next!==mode){for(const key of ['repo','runid','path'])$(key).value=next==='live'?liveValues[key]:({repo:'demo/python-api',runid:'1482',path:demoExample().path})[key];}
 mode=next;
 document.querySelectorAll('.mode').forEach(button=>{const active=button.dataset.mode===mode;button.classList.toggle('selected',active);button.setAttribute('aria-pressed',String(active));});
 $('liveInputs').hidden=mode!=='live';$('liveDetails').hidden=mode!=='live';$('demoOptions').hidden=mode!=='demo';
 for(const key of ['repo','runid','path'])$(key).disabled=mode!=='live';
 $('modeStat').textContent=mode==='live'?'Live':'Demo';
 $('modeNotice').textContent=mode==='demo'?'Sample data only. No external services are called and no code is changed.':'Real service calls through Produck. A repair is published only after you review and approve it.';
 $('start').textContent=mode==='demo'?'Analyze sample failure':'Analyze failed GitHub build';$('investigationError').hidden=true;connectionLabel();
 if(changed){
  current=null;$('repairReview').hidden=true;$('operationDetails').hidden=true;$('traceDetails').open=false;$('trace').replaceChildren(el('p','No investigation has started.'));$('runBadge').textContent='Not started';
  $('runSummary').replaceChildren(el('h3',mode==='demo'?'Try a sample to see its explanation.':'Ready to investigate your GitHub build.'),el('p',mode==='demo'?'Choose a sample problem, then click Analyze sample failure.':'Enter a repository and failed run above, or load them through Produck. Then click Analyze failed GitHub build.','muted'));journey(1);
 }

}
function moveTo(id){const target=$(id);target.scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'start'});target.tabIndex=-1;target.focus({preventScroll:true});}
function journey(step,complete=false){document.querySelectorAll('[data-step]').forEach(item=>{const number=Number(item.dataset.step);item.classList.toggle('done',number<step||(complete&&number===step));item.classList.toggle('current',number===step&&!complete);if(number===step&&!complete)item.setAttribute('aria-current','step');else item.removeAttribute('aria-current');});}
document.querySelectorAll('.mode').forEach(button=>button.onclick=()=>selectMode(button.dataset.mode));
$('tryDemo').onclick=()=>{if(investigating)return;selectMode('demo');$('scenario').value='dependency';$('scenario').onchange();$('runForm').requestSubmit();};
$('useLive').onclick=()=>{selectMode('live');moveTo('investigationWorkspace');$('repo').focus({preventScroll:true});};
$('viewRealEvidence').onclick=()=>{tab('history');moveTo('showcaseSlot');};

function render(run){current=run;$('runBadge').textContent=run.mode.toUpperCase()+' · '+run.status.toUpperCase();let t=$('trace');t.className='timeline';t.replaceChildren();if(run.statuses)t.append(statusList(run.statuses));for(const s of run.trace){let row=el('div','', 'step '+s.status),bullet=el('div',s.status==='failed'?'×':s.status==='ok'?'✓':'•','bullet'),info=el('div','');info.append(el('b',s.stage),el('small',s.detail));row.append(bullet,info,el('div',s.elapsed_ms==null?s.time:s.elapsed_ms+' ms','time'));t.append(row)}
 const d=$('diagnosis');d.className='';d.replaceChildren();$('diagTag').textContent=run.diagnosis?.eligible?'PATCH READY':'NO PATCH';if(run.diagnosis){d.append(el('h3',run.diagnosis.category),el('p',run.diagnosis.reason,'muted'));if(run.diagnosis.diff){const p=el('pre','','code');run.diagnosis.diff.split('\n').forEach(l=>p.append(el('span',l,'diffline '+(l.startsWith('+')?'plus':l.startsWith('-')?'minus':''))));d.append(p)}}
 if(run.diagnosis?.inspection){const info=run.diagnosis.inspection;d.append(el('p','File inspection: '+info.kind+' / syntax '+info.syntax+(info.parser?' / '+info.parser:''),'notice'));if(info.line)d.append(el('p','Parser location: line '+info.line+(info.column?', column '+info.column:''),'muted'));if(run.diagnosis.suggested_targets?.length)d.append(el('p','Suggested next files: '+run.diagnosis.suggested_targets.join(', '),'muted'));}
 if(run.logs){const details=document.createElement('details');details.append(el('summary','View CI log evidence'),el('pre',run.logs,'code'));d.append(details)}
 for(const [key,label] of [['discovery_evidence','Produck route discovery (technical)'],['second_service_evidence','Dependency advisory responses (technical)']]){if(run[key]){const details=el('details');details.append(el('summary',label),el('pre',run[key],'code'));d.append(details);}}

 let a=$('approval');a.replaceChildren();if(run.mode!=='live'){a.append(el('h3','The demo ends with a proposed fix.'),el('p','This sample did not change a repository or run a real build. In live mode, you approve a pull request here, then check the build on its repair commit.','muted'));const proof=el('button','See a recorded repair on GitHub','secondary');proof.onclick=()=>{tab('history');moveTo('showcaseSlot')};a.append(proof);return}
 if(run.status==='awaiting approval'){
  a.append(el('div','Static validation passed. Actual CI tests must still run after publication.','notice'));
  const check=document.createElement('input');check.type='checkbox';check.id='ack';
  const lab=el('label','I reviewed the diff and authorize one isolated repair branch, commit and pull request.');lab.htmlFor='ack';
  const c=el('div','','check');c.append(check,lab);a.append(c);
  const b=el('button','Approve & open GitHub pull request','primary');b.id='approveRepair';
  b.onclick=async()=>{if(!check.checked)return toast('Review the diff and check approval first.');b.disabled=true;try{render(await api('/api/runs/'+run.id+'/repair',{approved:true}));refresh()}catch(e){toast(e.message);b.disabled=false}};
  a.append(b);
 }
 else a.append(el('div',run.status,'notice'));if(run.pull_request?.commit){
  const pr=el('a','Repair PR #'+run.pull_request.number);pr.href=run.pull_request.url;pr.target='_blank';pr.rel='noopener noreferrer';a.append(pr);
  const v=el('button','Check the repaired build','secondary');v.onclick=async()=>{v.disabled=true;try{render(await api('/api/runs/'+run.id+'/verify',{}));refresh()}catch(e){toast(e.message);v.disabled=false}};a.append(v);
  for(const r of run.ci?.runs||[]){const l=el('a',r.name+' ('+r.event+'): '+(r.conclusion||r.status),'notice');l.href=r.html_url;l.target='_blank';l.rel='noopener noreferrer';a.append(l)}
 }
 if(run.write_receipt)a.append(el('pre',run.write_receipt,'code'));
}
$('scenario').onchange=()=>{
 if(mode==='demo')$('path').value=demoExample().path;
 $('scenarioHelp').textContent=demoExample().help;
};
api('/api/file-support').then(support=>{
 expandedFilesReady=true;demoExamples=support.demos;
 const previous=$('scenario').value;$('scenario').replaceChildren();
 for(const [key,item] of Object.entries(demoExamples))$('scenario').add(new Option(item.label,key));
 $('scenario').value=previous in demoExamples?previous:'dependency';$('scenario').onchange();
 $('fileSupportStatus').textContent=support.generic_text_inspection?'Text-file inspection is active for any extension (UTF-8, up to 100 KB). One file per investigation. Automatic fixes depend on the error and format.':'Expanded format support is active. Restart the backend to enable inspection of other text-file extensions.';
}).catch(()=>{$('fileSupportStatus').textContent='Restart the PipelineMedic backend and refresh to enable the expanded file support. The running server has not advertised the new capabilities.';});

$('runForm').onsubmit=async event=>{
 event.preventDefault();if(investigating)return;
 if(mode==='live'&&!expandedFilesReady&&$('path').value!=='requirements.txt'&&!/^\.github\/workflows\/[A-Za-z0-9_.-]+\.ya?ml$/.test($('path').value)){$('investigationError').textContent='Restart the backend and refresh before using the expanded file types.';$('investigationError').hidden=false;return;}
 investigating=true;
 const controls=[$('start'),$('tryDemo'),$('useLive'),$('scenario'),...document.querySelectorAll('.mode')];controls.forEach(c=>c.disabled=true);
 $('start').textContent=mode==='demo'?'Analyzing the sample…':'Reading the failed build…';$('investigationError').hidden=true;$('repairReview').hidden=true;$('operationDetails').hidden=true;
 current=null;$('runBadge').textContent='Investigating';$('runSummary').replaceChildren(el('h3','Reading the failure…'),el('p',mode==='demo'?'Using local sample logs. No external services are called.':'Reading evidence through Produck. This can take a little time.','muted'));$('trace').replaceChildren();journey(2);
 try{
  const run=await api('/api/runs',{mode,scenario:$('scenario').value,simulate_recovery:$('simulateRecovery').checked,repo:mode==='demo'?'demo/python-api':$('repo').value,run_id:mode==='demo'?'1482':$('runid').value,file_path:$('path').value});
  render(run);await refresh();if(!$('overview').hidden)moveTo('runSummary');
 }catch(error){
  $('investigationError').textContent=error.message;$('investigationError').hidden=false;$('runBadge').textContent='Could not investigate';
  $('runSummary').replaceChildren(el('h3','The investigation could not start.'),el('p',error.message,'inline-error'),el('p','Check the message, then try again. Live mode also needs a working Produck connection.','muted'));
 }finally{investigating=false;controls.forEach(c=>c.disabled=false);$('start').textContent=mode==='demo'?'Analyze sample failure':'Analyze failed GitHub build';}
};

$('checkTools').onclick=async()=>{try{$('toolsOutput').textContent='Connecting…';let r=await api('/api/tools');$('toolsOutput').textContent=JSON.stringify(r,null,2);$('connection').textContent='Produck tools listed · GitHub access not checked'}catch(e){$('toolsOutput').textContent=e.message;toast(e.message)}};
$('discover').onclick=async()=>{try{$('discoverOutput').textContent='Searching…';let r=await api('/api/discover',{code:$('searchCode').value});$('discoverOutput').textContent=r.result}catch(e){$('discoverOutput').textContent=e.message}};
async function refresh(){try{const list=await api('/api/runs');$('total').textContent=list.length;$('proposals').textContent=list.filter(r=>r.diagnosis?.eligible).length;$('submitted').textContent=list.filter(r=>r.status.startsWith('repair submitted')).length;const visible=list.filter(r=>!$('historyFilter')?.value||r.mode===$('historyFilter').value);const h=$('historyList');h.replaceChildren();h.className=visible.length?'':'empty';if(!visible.length)h.textContent='No investigations in this view.';visible.forEach(r=>{const b=el('button','','historybtn');let l=el('div',r.repo+' #'+r.run_id);l.append(el('small',' · '+r.mode+' · '+r.id));b.append(l,el('span',r.status));b.onclick=()=>{render(r);tab('overview');moveTo('runSummary')};h.append(b)})}catch(e){toast(e.message)}}
$('refresh').onclick=refresh;api('/api/status').then(result=>{backendStatus=result;connectionLabel()}).catch(error=>toast(error.message));refresh();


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
setup.append(links,verify,receipts);$('routes').querySelector('.setup-explainer').after(setup);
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

const evidencePanel=el('article','','panel routepanel');evidencePanel.append(el('h2','Produck execution evidence'));const evidenceBody=el('div','Select an investigation to see provider operations.','notice');evidencePanel.append(evidenceBody);$('operationSlot').append(evidencePanel);
const renderOriginal=render;
render=function(run){renderOriginal(run);evidenceBody.replaceChildren();const calls=run.provider_calls||[];evidenceBody.append(el('p',run.mode==='demo'?'Simulation: no live API operations.':calls.length+' recorded provider operation attempts (including blocked routes). These are not billed-credit counts.'));for(const call of calls)evidenceBody.append(el('p',call.operation+' / '+(call.transport||'unavailable')+' / '+call.outcome+' / '+call.elapsed_ms+' ms'));const download=el('a','Download investigation evidence','secondary');download.href='/api/runs/'+encodeURIComponent(run.id)+'/evidence';download.download='pipelinemedic-'+run.id+'-evidence.json';evidenceBody.append(download)};

// Persisted history and reference evidence never manufacture a successful run.
const historyFilter=document.createElement('select');historyFilter.id='historyFilter';historyFilter.setAttribute('aria-label','Filter investigation history');
for(const [label,value] of [['All investigations',''],['Live only','live'],['Simulations only','demo']])historyFilter.add(new Option(label,value));
historyFilter.onchange=refresh;$('historyList').before(historyFilter);

const reviewPanel=el('details','','review-evidence');
reviewPanel.append(el('summary','Supporting log lines & safety checks'));
const reviewBody=el('div','Investigate a failure to see the supporting log lines and patch scope.','muted');
reviewPanel.append(reviewBody);$('reviewSlot').append(reviewPanel);
const renderWithOperations=render;
render=function(run){
 renderWithOperations(run);reviewBody.replaceChildren();
 const review=run.review;
 if(!review){reviewBody.append(el('p','This older investigation has no structured review summary. Inspect its original logs and diff.','muted'));return;}
 const summary=el('div','','review-summary');
 summary.append(el('span',run.mode==='demo'?'SIMULATED EVIDENCE':'LIVE LOG EVIDENCE','tag'),el('span',review.scope.files+' proposed file change(s)','tag'),el('span','Test source unchanged','tag'));
 reviewBody.append(summary,el('h3','Why this fix?'),el('p',run.diagnosis?.reason||'No supported repair matched.'));
 for(const cite of review.evidence){const block=el('div','','log-citation');block.append(el('small',review.source+' / line '+cite.line));const code=el('pre','','code');code.append(el('mark',cite.text));block.append(code);reviewBody.append(block);}
 if(!review.evidence.length)reviewBody.append(el('p','No matching log excerpt is available in this summary. Review the original CI evidence and the inspection findings.','notice'));
 reviewBody.append(el('p','Target: '+review.scope.file,'muted'));
 const check=review.dependency;
 if(check){const ids=(check.advisories||[]).map(a=>a.id||'Unidentified advisory');reviewBody.append(el('h3','Proposed dependency: '+check.package+' '+check.version),el('p',ids.length?'Blocked by known advisories: '+ids.join(', '):'OSV returned no known advisories for this exact version.','notice'));}
 else reviewBody.append(el('p',run.mode==='demo'?'OSV is not called in simulation mode.':'No proposed dependency advisory result is available.','muted'));
 reviewBody.append(el('h3','Verification boundary'),el('p',review.validation,'muted'),el('p',run.mode==='demo'?'CI: simulated; no real build ran.':'CI: '+(run.ci?.state||'not verified for the repair commit')+'.','notice'),el('p',review.uncertainty,'muted'));
 if(review.related_verified_repairs.length){reviewBody.append(el('h3','Previously verified repairs of this type'),el('p','Historical context only. This patch still needs its own review and CI.','muted'));for(const prior of review.related_verified_repairs){const b=el('button',prior.repo+' / '+prior.id,'secondary');b.onclick=async()=>{try{render(await api('/api/runs/'+encodeURIComponent(prior.id)))}catch(e){toast(e.message)}};reviewBody.append(b);}}
};

const showcasePanel=el('article','','panel routepanel');showcasePanel.append(el('h2','Recorded live repair evidence'));
const showcaseBody=el('div','Loading reference links...','muted');showcasePanel.append(showcaseBody);$('showcaseSlot').append(showcasePanel);
api('/api/showcase').then(data=>{showcaseBody.replaceChildren(el('p',data.note),el('p',data.scope));const links=el('div','','showcase-links');for(const [label,key] of [['1. Failed build','failed_run'],['2. Repair PR #3','repair_pr'],['3. Repaired CI','passing_run']]){const link=el('a',label,'secondary');link.href=data[key];link.target='_blank';link.rel='noopener noreferrer';links.append(link);}showcaseBody.append(links);}).catch(()=>{showcaseBody.textContent='Restart the backend to load recorded reference links. The README also contains this evidence.';});

// Explain the outcome before exposing the detailed trace or publication controls.
const renderWithReview=render;
render=function(run){
 renderWithReview(run);$('repairReview').hidden=false;$('operationDetails').hidden=false;
 const summary=$('runSummary');summary.replaceChildren();
 summary.append(el('span',run.mode==='demo'?'SAMPLE RESULT · SIMULATED':'YOUR GITHUB BUILD · LIVE','tag'));
 const stopped=run.status==='failed'||run.status.includes('unknown')||run.status.includes('publication failed');
 if(stopped){
  summary.append(el('h3','This investigation needs attention.'),el('p',run.trace.filter(t=>t.status==='failed').at(-1)?.detail||run.status,'inline-error'),el('p','Open the activity below for the failing step. Resolve it before publishing a repair.','muted'));$('traceDetails').open=true;journey(2);return;
 }
 if(!run.diagnosis?.eligible){summary.append(el('h3','This failure needs a developer.'),el('p',run.diagnosis?.reason||'No supported repair was found.','muted'));journey(2);return;}
 const titles={'Missing Python dependency':'A required Python package is missing.','Incorrect build command':'The workflow uses the wrong build command.','Incorrect test entrypoint':'The workflow cannot find its test command.'};
 summary.append(el('h3',titles[run.diagnosis.category]||run.diagnosis.category),el('p',run.diagnosis.reason,'muted'));
 const next=el('div','','next-action');
 if(run.pull_request?.commit){next.append(el('strong',run.ci?.state==='passed'?'The repaired build passed. Review the pull request before merging.':run.ci?.state==='failed'?'The repaired build still failed. It needs further investigation.':'The pull request is open. Next, check the build on its repair commit.'));journey(4,run.ci?.state==='passed');}
 else {next.append(el('strong','Next: review the proposed change below.'),el('p',run.mode==='demo'?'The sample prepares a patch only. It does not prove a real build will pass.':'No repair has been published. You decide whether to open a pull request.'));journey(3);}
 const go=el('button',run.pull_request?.commit?'View the pull request & build result':'Review the proposed change','secondary');go.onclick=()=>moveTo('repairReview');next.append(go);summary.append(next);
};
selectMode('demo');journey(1);

// Optional container test comparison. No shell commands or credentials are accepted from the UI.
const sandboxPanel=el('details','','sandbox-panel');sandboxPanel.append(el('summary','Optional: test the patch in a Docker sandbox'));
const sandboxBody=el('div');sandboxPanel.append(sandboxBody);$('reviewSlot').prepend(sandboxPanel);
const renderBeforeSandbox=render;
render=function(run){
 renderBeforeSandbox(run);sandboxBody.replaceChildren();sandboxPanel.firstChild.textContent=backendStatus?.sandbox_required?'Required: validate in the Docker sandbox':'Optional: test the patch in a Docker sandbox';
 sandboxBody.append(el('p','Runs selected Python tests before and after the dependency fix in separate containers. Network access is disabled; credentials are not supplied. Full GitHub CI is still required.','muted'));
 if(!backendStatus?.sandbox_supported){sandboxBody.append(el('p','Restart the PipelineMedic backend, then refresh this page to enable sandbox validation. The running backend has not advertised sandbox support yet.','notice'));return;}
 if(run.file_path!=='requirements.txt'||run.diagnosis?.category!=='Missing Python dependency'){sandboxBody.append(el('p','The Docker sandbox currently validates requirements.txt dependency repairs only. Other file types need separate runtime validation.','notice'));if(backendStatus?.sandbox_required&&$('approveRepair')){$('approveRepair').disabled=true;$('approval').prepend(el('p','This backend requires sandbox validation. The current sandbox adapter cannot validate this file type.','notice'));}return;}
 const checked=run.sandbox;
 const state=checked?.state||'not_run';
 sandboxBody.append(el('p','Sandbox: '+state.replaceAll('_',' '),'notice'));
 if(checked?.message)sandboxBody.append(el('p',checked.message,'muted'));
 if(checked?.source)sandboxBody.append(el('p','Input: '+checked.source.kind+(checked.source.commit?' / '+checked.source.commit.slice(0,12):''),'muted'));
 if(checked?.source?.files)sandboxBody.append(el('p','Snapshot files: '+Object.keys(checked.source.files).join(', ')+'. Editing the selection does not validate new files; run the comparison again.','field-help'));
 if(checked?.baseline||checked?.patched){for(const [label,key] of [['Original dependency list','baseline'],['Proposed dependency list','patched']]){const attempt=checked[key];if(!attempt)continue;sandboxBody.append(el('p',label+': '+attempt.state+(attempt.tests?' / '+attempt.tests+' test(s)':'')+' / cleanup '+(attempt.cleanup_confirmed?'confirmed':'not confirmed')));const logs=el('details');logs.append(el('summary',label+' output'),el('pre',attempt.log||attempt.message||'No test output.','code'));sandboxBody.append(logs);}}
 const policy=el('small','Limits: 1 CPU, 256 MB memory, 64 processes, 30 seconds per attempt; read-only source and root filesystem. Containers are not a VM security boundary.');sandboxBody.append(policy);
 const instructions=el('details');instructions.append(el('summary','Docker and offline dependency setup'),el('p','Install and start Docker Desktop with Linux containers. Build the trusted runner once from the project folder:','field-help'),el('pre','docker build -t pipelinemedic-sandbox:1 ./sandbox','code'),el('p','For dependency repairs, prepare compatible Linux Python 3.11 wheels in .local/sandbox-wheels, using the exact versions from the proposed manifest. See SANDBOX.md in the project. Tests never download packages.','field-help'));sandboxBody.append(instructions);
 const setup=el('button','Check Docker setup','secondary');setup.type='button';const setupOutput=el('p','','field-help');
 setup.onclick=async()=>{setup.disabled=true;try{const result=await api('/api/sandbox/status');setupOutput.textContent=result.message+(result.required?' Sandbox pass is required for publication.':' Sandbox is optional on this backend.');}catch(error){setupOutput.textContent=error.message+' Restart the backend if the sandbox endpoint is not available.';}finally{setup.disabled=false}};
 sandboxBody.append(setup,setupOutput);
 if(run.status==='awaiting approval'){
  const paths=el('textarea');paths.value=(checked?.selected_paths||['tests/test_url.py']).join('\n');paths.setAttribute('aria-label','Python files to include in sandbox');paths.spellcheck=false;
  if(run.mode==='live'){sandboxBody.append(el('p','Include test and supporting Python files from the failed commit, one path per line (up to 11). At least one tests/test*.py is required. Other repository files are not included.','field-help'),paths);}
  else sandboxBody.append(el('p','Demo uses a generated import test. If Docker runs it, that is real container execution on synthetic input, not real GitHub CI.','field-help'));
  const validate=el('button',state==='not_run'?'Run isolated test comparison':'Run sandbox comparison again','secondary');validate.type='button';
  validate.onclick=async()=>{validate.disabled=true;setupOutput.textContent='Checking Docker, loading the snapshot and comparing selected tests…';const approve=$('approveRepair');if(approve)approve.disabled=true;try{render(await api('/api/runs/'+encodeURIComponent(run.id)+'/sandbox',{files:paths.value.split(/\r?\n/).map(p=>p.trim()).filter(Boolean)}));}catch(error){setupOutput.textContent=error.message;}finally{validate.disabled=false;const button=$('approveRepair');if(button)button.disabled=(!['not_run','unavailable','passed'].includes(current?.sandbox?.state||'not_run'))||(!!backendStatus?.sandbox_required&&current?.sandbox?.state!=='passed');}};
  sandboxBody.append(validate);
 }
 if(run.mode==='live'&&run.status==='awaiting approval'){
  const required=!!backendStatus?.sandbox_required;
  $('approval').prepend(el('p',state==='passed'?'Selected snapshot tests failed before the patch and passed afterwards. Verify full CI after publishing.':required?'Sandbox pass is required before publishing this patch.':'Sandbox has not verified a failing-to-passing test comparison. Publication remains a separate reviewed action.','notice'));
  if($('approveRepair'))$('approveRepair').disabled=!['not_run','unavailable','passed'].includes(state)||(required&&state!=='passed');
 }
};
