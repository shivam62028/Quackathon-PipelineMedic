const $=id=>document.getElementById(id);let mode='demo',current=null,investigating=false,backendStatus=null;
let liveValues={repo:'',runid:'',path:'requirements.txt'};
let expandedFilesReady=false;
let demoExamples={dependency:{path:'requirements.txt',help:'Add an allowlisted missing package to the sample dependency list.'},npm:{path:'.github/workflows/ci.yml',help:'Correct the sample npm command.'},pytest:{path:'.github/workflows/ci.yml',help:'Correct the sample pytest entrypoint.'}};
const sampleLogs={
 dependency:['python -m pytest','Collecting tests/test_api.py','Traceback (most recent call last):','  File "tests/test_api.py", line 1','    import httpx',"ModuleNotFoundError: No module named 'httpx'"],
 npm:['npm build','Running the build step','npm error Unknown command: build'],
 pytest:['pytest -q','Starting test suite','pytest: command not found'],
 pyproject:['python -m pytest','Loading project dependencies from pyproject.toml','  import httpx',"ModuleNotFoundError: No module named 'httpx'"],
 setupcfg:['python -m pytest','Loading dependencies from setup.cfg','  import httpx',"ModuleNotFoundError: No module named 'httpx'"],
 json:['npm install','Reading package.json','npm ERR! EJSONPARSE package.json: Unexpected token }'],
 python:['python src/app.py','  File "src/app.py", line 1','    print "Hello"', "SyntaxError: Missing parentheses in call to 'print'"],
 dockerfile:['docker build .','Step 2/2 : RUN npm build','npm error Unknown command: build'],
 makefile:['make build','npm build','npm error Unknown command: build'],
 shell:['sh scripts/test.sh','Running tests','pytest: command not found'],
 typescript:['npm test','src/app.ts:2','  console.log(items.length);',"TypeError: Cannot read properties of null (reading 'length')"]
};
// The sample diagram is illustrative. Only the selected failure is sent to the demo endpoint.
const samples={
 dependency:['Missing Python package','Test','python-api'],
 npm:['Incorrect npm command','Build','web-client'],
 pytest:['Missing pytest command','Test','python-api'],
 pyproject:['Missing package in pyproject.toml','Test','python-api'],
 setupcfg:['Missing package in setup.cfg','Test','python-api'],
 json:['Invalid package.json','Install','web-client'],
 python:['Python syntax error','Run','python-api'],
 dockerfile:['Docker build failure','Build','web-client'],
 makefile:['Makefile command error','Build','web-client'],
 shell:['Shell test command error','Test','python-api'],
 typescript:['TypeScript runtime error','Test','web-client']
};
const sampleRepo=()=> 'demo/'+(samples[$('scenario').value]?.[2]||'python-api');
let copyTimer;
function showLog(job){
 const [name,state,duration,lines]=job;
 $('logTitle').textContent=name+' output';
 const output=$('logLines');
 output.replaceChildren();
 lines.forEach((line,i)=>{
  const type=state==='failed'&&i===lines.length-2?'error-line':line.startsWith('$')?'command':i===lines.length-1?'exit-line':'';
  const row=el('div','',type);
  row.append(el('span',String(i+1)),el('code',line));
  output.append(row);
 });
 const copy=$('copyLog'),label=copy.querySelector('span');
 clearTimeout(copyTimer);
 label.textContent='Copy log';
 copy.onclick=async()=>{
  try{
   await navigator.clipboard.writeText(lines.join('\n'));
   label.textContent='Copied';
   copyTimer=setTimeout(()=>label.textContent='Copy log',1800);
  }catch{toast('Select the log text to copy it manually.')}
 };
}
function previewLog(){
 if(mode!=='demo'||investigating)return;
 current=null;
 $('execution').hidden=$('repairReview').hidden=$('operationDetails').hidden=true;
 $('investigationError').hidden=true;
 $('traceDetails').open=false;
 const key=$('scenario').value, repo=sampleRepo();
 const task=samples[key]?.[1]||'Test';
 const command=sampleLogs[key]||['Selected sample','Build failed'];
 const python=repo==='demo/python-api';
 $('sampleRepo').textContent=repo;
 const jobs=[
  ['Checkout','passed','2s',['$ actions/checkout@v4','Fetching '+repo,'Checked out main.','Process exited with code 0.']],
  ['Setup','passed','5s',python?['$ actions/setup-python@v5','Using Python 3.11','Process exited with code 0.']:['$ actions/setup-node@v4','Using Node.js 22','Process exited with code 0.']],
  ['Checks','passed','3s',['$ git diff --check HEAD~1 HEAD','No whitespace errors.','Process exited with code 0.']],
  [task,'failed','8s',['$ '+command[0],...command.slice(1),'Process exited with code 1.']],
  ['Deploy','skipped','', ['Skipped because the '+task.toLowerCase()+' job failed.','No deployment started.']]
 ];
 const graph=$('graph');
 graph.querySelectorAll('button').forEach(button=>button.remove());
 const buttons=jobs.map((job,i)=>{
  const [name,state,time]=job;
  const button=el('button','','job '+state);
  button.type='button';
  button.title='View '+name.toLowerCase()+' output';
  button.setAttribute('aria-label',name+', '+state+(time?', '+time:'')+'. Show log');
  button.setAttribute('aria-controls','stageLog');
  button.setAttribute('aria-pressed',String(state==='failed'));
  const symbol=el('span','','job-icon');
  symbol.setAttribute('aria-hidden','true');
  button.append(symbol,el('strong',name),el('small',time||'Skipped'));
  button.onclick=()=>{
   buttons.forEach(item=>item.setAttribute('aria-pressed',String(item===button)));
   showLog(job);
  };
  graph.append(button);
  return button;
 });
 showLog(jobs[3]);
}
const demoExample=()=>demoExamples[$('scenario').value]||demoExamples.dependency;
try{localStorage.removeItem('pm-routes')}catch{} // Route snippets are no longer used.
$('searchCode').value = 'async () => ({github: await produck.search("Actions workflow logs repository contents",{provider:"github",limit:3}),osv: await produck.search("package version vulnerabilities",{provider:"osv",limit:3})})';
const el=(tag,txt,cls)=>{const e=document.createElement(tag);e.textContent=txt;if(cls)e.className=cls;return e};
function toast(t){$('toast').textContent=t;$('toast').style.display='block';setTimeout(()=>$('toast').style.display='none',4500)}
const STATES={ok:'OK',failed:'Failed',unknown:'Unknown',pending:'Waiting',not_run:'Not checked'};
function statusList(rows){const list=el('ul','','statuses');for(const s of rows){const item=el('li','','status-'+s.state);item.append(el('b',s.label),el('span',STATES[s.state]||s.state,'status-state'),el('small',s.detail));list.append(item)}return list}
async function api(path,body){
 let r;try{r=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})}
 catch(e){backendStatus=null;$('connection').dataset.state='offline';$('connection').textContent='Offline';throw Error('Cannot reach the PipelineMedic backend. Start the server on port 8067, then reload http://127.0.0.1:8067.');}
 const raw=await r.text();let data;try{data=JSON.parse(raw)}catch{throw Error('Backend returned an unexpected response (HTTP '+r.status+'). Open the app through http://127.0.0.1:8067.');}
 if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:(data.detail?.message||JSON.stringify(data.detail)));return data;
}

function tab(name){
 const headings={routes:['Services','Integrations','Connect GitHub through Produck to read failed builds and check package versions against OSV.'],history:['Evidence','Run history','Revisit a saved investigation or follow a verified repair from failure to passing CI.']};
 $('sectionIntro').hidden=name==='overview';
 window.scrollTo(0,0);
 const h=headings[name];if(h){$('breadcrumb').textContent=h[0];$('pageTitle').textContent=h[1];$('pageDescription').textContent=h[2];}
document.querySelectorAll('.tab').forEach(e=>e.hidden=e.id!==name);document.querySelectorAll('.navitem').forEach(e=>e.classList.toggle('active',e.dataset.tab===name));document.querySelectorAll('.navitem').forEach(e=>e.setAttribute('aria-current',e.dataset.tab===name?'page':'false'));if(name==='history')refresh()}
document.querySelectorAll('[data-tab]').forEach(e=>e.onclick=()=>tab(e.dataset.tab));document.querySelectorAll('[data-go]').forEach(e=>e.onclick=()=>tab(e.dataset.go));
function connectionLabel(){
 if(!backendStatus)return;
 $('connection').dataset.state='online';
 $('connection').textContent='Local server';
 $('connection').title='PipelineMedic is running on this computer';
 if(mode==='live')$('modeNotice').textContent=backendStatus.key_configured?'Uses live Produck calls. You approve each pull request.':'Set up your Produck key in Integrations before analyzing a live build.';

}
function clearInvestigation(){
 current=null;
 $('execution').hidden=$('repairReview').hidden=$('operationDetails').hidden=true;
 $('traceDetails').open=false;
 $('investigationError').hidden=true;
}
function showUpdatedRun(previous,updated){
 if(current===previous)render(updated);
}
function selectMode(next){
 if(investigating)return;
 const changed=next!==mode;
 if(mode==='live'&&next!=='live')liveValues={repo:$('repo').value,runid:$('runid').value,path:$('path').value};
 if(next!==mode){for(const key of ['repo','runid','path'])$(key).value=next==='live'?liveValues[key]:({repo:'demo/python-api',runid:'1482',path:demoExample().path})[key];}
 mode=next;
 document.querySelectorAll('.mode').forEach(button=>{const active=button.dataset.mode===mode;button.classList.toggle('selected',active);button.setAttribute('aria-pressed',String(active));});
 $('demoSettings').hidden=mode!=='demo';
 $('liveInputs').hidden=mode!=='live';$('liveDetails').hidden=mode!=='live';$('demoOptions').hidden=mode!=='demo';
 for(const key of ['repo','runid','path'])$(key).disabled=mode!=='live';
 $('modeStat').textContent=mode==='live'?'Live':'Demo';
 $('modeNotice').textContent=mode==='demo'?'Simulated run. No changes to GitHub.':'Real service calls through Produck. A repair is published only after you review and approve it.';
 $('startLabel').textContent=mode==='demo'?'Analyze failure':'Analyze GitHub run';$('investigationError').hidden=true;connectionLabel();
 if(changed){
  clearInvestigation();
  if(mode==='demo')previewLog();
 }
}
function moveTo(id){const target=$(id);target.scrollIntoView({behavior:window.matchMedia('(prefers-reduced-motion: reduce)').matches?'instant':'smooth',block:'start'});target.tabIndex=-1;target.focus({preventScroll:true});}
document.querySelectorAll('.mode').forEach(button=>button.onclick=()=>selectMode(button.dataset.mode));
$('viewRealEvidence').onclick=()=>{tab('history');moveTo('showcaseSlot');};

function sourceNotice(run){
 if(run.source_notice)return run.source_notice;
 if(run.status.includes('publication failed')&&run.trace.at(-1)?.detail?.startsWith('Source file changed;'))
  return 'The file changed since this build. No new PR was created. Analyze the run again to check whether the fix is already present.';
}
function render(run){current=run;$('execution').hidden=false;$('resultTitle').textContent='Diagnosis';$('runBadge').className='tag';$('runBadge').textContent=run.mode==='demo'?'Simulated result':run.status;let t=$('trace');t.className='timeline';t.replaceChildren();if(run.statuses)t.append(statusList(run.statuses));for(const s of run.trace){let row=el('div','', 'step '+s.status),bullet=el('div',s.status==='failed'?'×':s.status==='ok'?'✓':'•','bullet'),info=el('div','');info.append(el('b',s.stage),el('small',s.detail));row.append(bullet,info,el('div',s.elapsed_ms==null?s.time:s.elapsed_ms+' ms','time'));t.append(row)}
 const d=$('diagnosis');d.className='';d.replaceChildren();$('diagTag').textContent=run.diagnosis?.eligible?'PATCH READY':'NO PATCH';if(run.diagnosis){d.append(el('p',run.file_path,'result-source'));if(run.diagnosis.diff){const p=el('pre','','code');run.diagnosis.diff.split('\n').forEach(l=>p.append(el('span',l,'diffline '+(l.startsWith('+')?'plus':l.startsWith('-')?'minus':''))));d.append(p)}}
 if(run.diagnosis?.inspection){const info=run.diagnosis.inspection;d.append(el('p',info.syntax==='not_checked'?'No syntax check for this format.':(info.parser||info.kind)+' syntax check: '+info.syntax,'notice'));if(info.line)d.append(el('p','Parser location: line '+info.line+(info.column?', column '+info.column:''),'muted'));if(run.diagnosis.suggested_targets?.length)d.append(el('p','Suggested next files: '+run.diagnosis.suggested_targets.join(', '),'muted'));}
 if(run.logs){const details=document.createElement('details');details.append(el('summary','View CI log evidence'),el('pre',run.logs,'code'));d.append(details)}
 for(const [key,label] of [['discovery_evidence','Produck route discovery (technical)'],['second_service_evidence','Dependency advisory responses (technical)']]){if(run[key]){const details=el('details');details.append(el('summary',label),el('pre',run[key],'code'));d.append(details);}}

 let a=$('approval');a.replaceChildren();if(run.mode!=='live'&&!run.diagnosis?.eligible){a.append(el('h3','No patch to approve'),el('p','Review the log with a developer. This sample leaves the source unchanged.','muted'));return}if(run.mode!=='live'){a.append(el('h3','The demo ends with a proposed fix.'),el('p','This sample did not change a repository or run a real build. In live mode, you approve a pull request here, then check the build on its repair commit.','muted'));const proof=el('button','See a recorded repair on GitHub','secondary');proof.onclick=()=>{tab('history');moveTo('showcaseSlot')};a.append(proof);return}
 const notice=sourceNotice(run);
 if(notice){
  $('diagTag').textContent='HISTORICAL PATCH';
  $('runBadge').textContent=run.source_notice?run.status:'Source changed';
  const link=el('a','View GitHub Actions','secondary');
  link.href='https://github.com/'+run.repo+'/actions';link.target='_blank';link.rel='noopener noreferrer';
  a.append(el('p',notice,'notice'),link);
  return;
 }
 if(run.status==='awaiting approval'){
  a.append(el('div','Static validation passed. Actual CI tests must still run after publication.','notice'));
  const check=document.createElement('input');check.type='checkbox';check.id='ack';
  const lab=el('label','I reviewed the diff and authorize one isolated repair branch, commit and pull request.');lab.htmlFor='ack';
  const c=el('div','','check');c.append(check,lab);a.append(c);
  const b=el('button','Approve & open GitHub pull request','primary');b.id='approveRepair';
  b.onclick=async()=>{if(!check.checked)return toast('Review the diff and check approval first.');b.disabled=true;try{showUpdatedRun(run,await api('/api/runs/'+run.id+'/repair',{approved:true}));refresh()}catch(e){toast(e.message);b.disabled=false}};
  a.append(b);
 }
 else a.append(el('div',run.status,'notice'));if(run.pull_request?.commit){
  const pr=el('a','Repair PR #'+run.pull_request.number);pr.href=run.pull_request.url;pr.target='_blank';pr.rel='noopener noreferrer';a.append(pr);
  const v=el('button','Check the repaired build','secondary');v.onclick=async()=>{v.disabled=true;try{showUpdatedRun(run,await api('/api/runs/'+run.id+'/verify',{}));refresh()}catch(e){
   toast(e.message);v.disabled=false;
   try{showUpdatedRun(run,await api('/api/runs/'+run.id))}catch{if(current===run)clearInvestigation()}
  }};a.append(v);
  for(const r of run.ci?.runs||[]){const l=el('a',r.name+' ('+r.event+'): '+(r.conclusion||r.status),'notice');l.href=r.html_url;l.target='_blank';l.rel='noopener noreferrer';a.append(l)}
 }
 if(run.write_receipt)a.append(el('pre',run.write_receipt,'code'));
}
$('scenario').onchange=()=>{
 if(mode==='demo'){$('path').value=demoExample().path;previewLog();}
 $('scenarioHelp').textContent=demoExample().help;
};
api('/api/file-support').then(support=>{
 expandedFilesReady=true;demoExamples=support.demos;
 const previous=$('scenario').value;$('scenario').replaceChildren();
 for(const [key,item] of Object.entries(demoExamples))$('scenario').add(new Option(samples[key]?.[0]||item.label,key));
 $('scenario').value=previous in demoExamples?previous:'dependency';if(!current&&!investigating)$('scenario').onchange();
 $('fileSupportStatus').textContent=support.generic_text_inspection?'One UTF-8 file per run, up to 100 KB. Fixes depend on the error and file type.':'Expanded format support is active. Restart the backend to enable inspection of other text-file extensions.';
}).catch(()=>{$('fileSupportStatus').textContent='Restart the PipelineMedic backend and refresh to enable the expanded file support. The running server has not advertised the new capabilities.';});

$('runForm').onsubmit=async event=>{
 event.preventDefault();if(investigating)return;
 if(mode==='live'&&!expandedFilesReady&&$('path').value!=='requirements.txt'&&!/^\.github\/workflows\/[A-Za-z0-9_.-]+\.ya?ml$/.test($('path').value)){$('investigationError').textContent='Restart the backend and refresh before using the expanded file types.';$('investigationError').hidden=false;return;}
 if(mode==='demo')$('graph').querySelector('.job.failed').click();
 investigating=true;$('execution').hidden=false;$('resultTitle').textContent='Diagnosis';$('runBadge').className='tag';
 const controls=[$('start'),$('scenario'),$('simulateRecovery'),...document.querySelectorAll('.mode'),...(mode==='live'?[$('repo'),$('runid'),$('path'),repoPick,runPick]:[])];controls.forEach(c=>c.disabled=true);
 $('startLabel').textContent=mode==='demo'?'Analyzing the sample…':'Reading the failed build…';$('investigationError').hidden=true;$('repairReview').hidden=true;$('operationDetails').hidden=true;
 current=null;$('runBadge').textContent='Investigating';$('runSummary').replaceChildren(el('h3','Reading the failure…'),el('p',mode==='demo'?'Using local sample logs. No external services are called.':'Reading evidence through Produck. This can take a little time.','muted'));$('trace').replaceChildren();
 try{
  const run=await api('/api/runs',{mode,scenario:$('scenario').value,simulate_recovery:$('simulateRecovery').checked,repo:mode==='demo'?sampleRepo():$('repo').value,run_id:mode==='demo'?'1482':$('runid').value,file_path:$('path').value});
  render(run);await refresh();if(!$('overview').hidden)moveTo('execution');
 }catch(error){
  $('investigationError').textContent=error.message;$('investigationError').hidden=false;$('runBadge').textContent='Could not investigate';
  $('runSummary').replaceChildren(el('h3','The investigation could not start.'),el('p',error.message,'inline-error'),el('p','Check the message, then try again. Live mode also needs a working Produck connection.','muted'));
 }finally{investigating=false;controls.forEach(c=>c.disabled=false);$('startLabel').textContent=mode==='demo'?'Analyze failure':'Analyze GitHub run';}
};

$('checkTools').onclick=async()=>{try{$('toolsOutput').textContent='Connecting…';let r=await api('/api/tools');$('toolsOutput').textContent=JSON.stringify(r,null,2);toast('Produck tools listed. GitHub access still needs a check.')}catch(e){$('toolsOutput').textContent=e.message;toast(e.message)}};
$('discover').onclick=async()=>{try{$('discoverOutput').textContent='Searching…';let r=await api('/api/discover',{code:$('searchCode').value});$('discoverOutput').textContent=r.result}catch(e){$('discoverOutput').textContent=e.message}};
function reopenRun(run){
 if(investigating)return toast('Wait for the current investigation to finish.');
 tab('overview');
 selectMode(run.mode);
 if(run.mode==='live'){
  $('repo').value=run.repo;
  $('runid').value=run.run_id;
  $('path').value=run.file_path;
  repoPick.hidden=runPick.hidden=true;
 }else{
  const key=Object.keys(demoExamples).find(k=>{
   if(demoExamples[k].path!==run.file_path)return false;
   if(k==='npm'||k==='pytest')return k===(run.diagnosis?.category==='Incorrect test entrypoint'?'pytest':'npm');
   return true;
  });
  if(key){$('scenario').value=key;$('scenario').onchange()}
 }
 render(run);
 moveTo('execution');
}
function historyRow(run){
 const row=el('button','','historybtn');
 const label=el('div','');
 const when=new Date(run.created*1000);
 const stamp=Number.isNaN(when.valueOf())?run.id:when.toLocaleString(undefined,{month:'short',day:'numeric',hour:'numeric',minute:'2-digit'});
 const detail=[run.mode==='demo'?'Sample':'GitHub',run.file_path,stamp].filter(Boolean);
 label.append(el('strong',run.repo+' #'+run.run_id),el('small',detail.join('  /  ')));
 const verdict=run.mode==='demo'&&run.status==='awaiting approval'?'Patch proposed':run.status;
 row.append(label,el('span',verdict));
 row.type='button';
 row.onclick=async()=>{
  row.disabled=true;
  try{reopenRun(await api('/api/runs/'+encodeURIComponent(run.id)))}
  catch(error){toast('Could not open this investigation. '+error.message)}
  finally{row.disabled=false}
 };
 return row;
}
async function refresh(){
 try{
  const list=await api('/api/runs');
  $('total').textContent=list.length;
  $('proposals').textContent=list.filter(r=>r.diagnosis?.eligible).length;
  $('submitted').textContent=list.filter(r=>r.pull_request?.commit).length;
  const filter=$('historyFilter')?.value;
  const visible=list.filter(r=>!filter||r.mode===filter);
  const history=$('historyList');
  history.replaceChildren(...visible.map(historyRow));
  history.className=visible.length?'':'empty';
  if(!visible.length)history.textContent='No investigations in this view.';
 }catch(e){toast(e.message)}
}
$('refresh').onclick=refresh;api('/api/status').then(result=>{backendStatus=result;connectionLabel()}).catch(error=>toast(error.message));refresh();


// Produck account setup and real service checks; credentials remain server-side.
const setup=el('article','','panel integration-setup');
setup.append(el('h2','Produck'),el('p','Manage your connected accounts and test access to GitHub and OSV.','muted'));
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
  const bad=r.statuses.find(s=>s.state==='failed');toast(r.repair_ready?'Read checks passed · writes not tested':'Needs attention: '+(bad?bad.label:'see checks'));
 }catch(e){receipts.replaceChildren(statusList([{label:'Backend',state:'failed',detail:e.message}]))}finally{verify.disabled=false}
};
setup.append(links,verify,receipts);$('routes').querySelector('.setup-explainer').after(setup);
const shortcut=el('button','Open integrations','text-link');shortcut.type='button';shortcut.onclick=()=>tab('routes');$('liveDetails').prepend(shortcut);

// Live selections are fetched through Produck only when requested.
const liveCatalog=el('div','','live-catalog');
const repoLoad=el('button','Load GitHub repositories','secondary');repoLoad.type='button';
const repoPick=document.createElement('select');repoPick.setAttribute('aria-label','Repositories available through Produck');repoPick.hidden=true;
const runsLoad=el('button','Find failed workflow runs','secondary');runsLoad.type='button';
const runPick=document.createElement('select');runPick.setAttribute('aria-label','Failed workflow run');runPick.hidden=true;
const catalogStatus=el('p','Browse up to 5 repositories and 10 failed runs through Produck.','muted');
repoLoad.onclick=async()=>{repoLoad.disabled=true;try{const r=await api('/api/produck/repositories');repoPick.replaceChildren(new Option('Choose a repository',''));for(const item of r.repositories)repoPick.add(new Option(item.name,item.name));repoPick.hidden=false;catalogStatus.textContent=r.repositories.length+' repositories received through Produck.';}catch(e){catalogStatus.textContent=e.message}finally{repoLoad.disabled=false}};
repoPick.onchange=()=>{if(repoPick.value){$('repo').value=repoPick.value;runPick.hidden=true;}};
runsLoad.onclick=async()=>{runsLoad.disabled=true;const repo=$('repo').value;try{const r=await api('/api/produck/failed-runs?repo='+encodeURIComponent(repo));if(repo!==$('repo').value)return;runPick.replaceChildren(new Option('Choose a failed run',''));for(const item of r.runs)runPick.add(new Option((item.name||'Workflow')+' #'+item.id+' / '+item.head_branch,item.id));runPick.hidden=!r.runs.length;catalogStatus.textContent=r.runs.length?r.runs.length+' failed runs received through Produck.':'No failed runs found in this query.';}catch(e){catalogStatus.textContent=e.message}finally{runsLoad.disabled=false}};
runPick.onchange=()=>{if(runPick.value)$('runid').value=runPick.value};
function attachPicker(id,button,picker,help){
 const input=$(id);
 const field=el('div','','picker-field');
 input.before(field);
 button.className='secondary';
 field.append(input,button);
 field.after(picker,$(help));
}
repoLoad.textContent='Browse repositories';
runsLoad.textContent='Find failed runs';
attachPicker('repo',repoLoad,repoPick,'repoHelp');
attachPicker('runid',runsLoad,runPick,'runHelp');
$('path').after($('pathHelp'));
liveCatalog.append(catalogStatus);
$('liveDetails').prepend(liveCatalog);
$('repo').addEventListener('input',()=>{repoPick.hidden=runPick.hidden=true;$('runid').value=''});
repoPick.addEventListener('change',()=>{$('runid').value=''});
for(const field of [repoPick,runPick,$('simulateRecovery')])field.addEventListener('change',clearInvestigation);
for(const id of ['repo','runid','path'])$(id).addEventListener('input',()=>{
 clearInvestigation();
 if(id==='repo'){runPick.hidden=true;repoPick.value='';catalogStatus.textContent='Load failed runs for this repository.'}
 if(id!=='path')runPick.value='';
});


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
historyFilter.onchange=refresh;
const historyTools=el('div','','history-tools');
historyTools.append(historyFilter,$('refresh'));
$('historyList').before(historyTools);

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
 if(review.related_verified_repairs.length){reviewBody.append(el('h3','Previously verified repairs of this type'),el('p','Historical context only. This patch still needs its own review and CI.','muted'));for(const prior of review.related_verified_repairs){const b=el('button',prior.repo+' / '+prior.id,'secondary');b.onclick=async()=>{try{reopenRun(await api('/api/runs/'+encodeURIComponent(prior.id)))}catch(e){toast(e.message)}};reviewBody.append(b);}}
};

const showcasePanel=el('article','','panel routepanel');showcasePanel.append(el('h2','From a failed test to a passing build'));
const showcaseBody=el('div','Loading reference links...','muted');showcasePanel.append(showcaseBody);$('showcaseSlot').append(showcasePanel);
api('/api/showcase').then(data=>{showcaseBody.replaceChildren(el('p','Recorded repair in '+data.repo+'. Open the GitHub links to see the original failure, the one-line dependency fix and the passing checks.'));const links=el('div','','showcase-links');for(const [label,key] of [['1. Failed build','failed_run'],['2. Repair PR #4','repair_pr'],['3. Passing merge CI','passing_run']]){const link=el('a',label,'secondary');link.href=data[key];link.target='_blank';link.rel='noopener noreferrer';links.append(link);}showcaseBody.append(links);}).catch(()=>{showcaseBody.textContent='Restart the backend to load recorded reference links. The README also contains this evidence.';});

// Explain the outcome before exposing the detailed trace or publication controls.
const renderWithReview=render;
render=function(run){
 renderWithReview(run);$('repairReview').hidden=false;$('operationDetails').hidden=false;
 const summary=$('runSummary');summary.replaceChildren();
 summary.append(el('p',run.repo+' #'+run.run_id+' / '+run.file_path,'result-source'));
 if(sourceNotice(run)){
  summary.append(el('h3',run.status==='patch already applied'?'This fix is already on the branch.':'The file changed after this build.'),el('p',sourceNotice(run),'muted'));
  return;
 }
 const stopped=run.status==='failed'||run.status.includes('unknown')||run.status.includes('publication failed')||run.status.includes('contents not verified');
 if(stopped){
  summary.append(el('h3','This investigation needs attention.'),el('p',run.trace.filter(t=>t.status==='failed').at(-1)?.detail||run.status,'inline-error'),el('p','Open the activity below for the failing step. Resolve it before publishing a repair.','muted'));$('traceDetails').open=true;return;
 }
 if(!run.diagnosis?.eligible){summary.append(el('h3','This failure needs a developer.'),el('p',run.diagnosis?.reason||'No supported repair was found.','muted'));return;}
 const titles={'Missing Python dependency':'A required Python package is missing.','Incorrect build command':'The build command is incorrect.','Incorrect test entrypoint':'The test command could not be found.'};
 summary.append(el('h3',titles[run.diagnosis.category]||run.diagnosis.category),el('p',run.diagnosis.reason,'muted'));
 const next=el('div','','next-action');
 if(run.pull_request?.commit){next.append(el('strong',run.ci?.state==='passed'?'The repaired build passed. See GitHub for the current merge status.':run.ci?.state==='failed'?'The repaired build still failed. It needs further investigation.':'Check the build on the repair commit and review the pull request on GitHub.'));}
 else {next.append(el('p',run.mode==='demo'?'The proposed change is ready to review. The sample leaves your repository untouched.':'Review the patch before opening a pull request.'));}
 const go=el('button',run.pull_request?.commit?'View the pull request & build result':'Review the proposed change','secondary');go.onclick=()=>moveTo('repairReview');next.append(go);summary.append(next);
};
selectMode('demo');previewLog();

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
  const paths=el('textarea');paths.value=(checked?.selected_paths||[run.mode==='demo'?'tests/test_import.py':'tests/test_url.py']).join('\n');paths.setAttribute('aria-label','Python files to include in sandbox');paths.spellcheck=false;
  if(run.mode==='live'){sandboxBody.append(el('p','Include test and supporting Python files from the failed commit, one path per line (up to 11). At least one tests/test*.py is required. Other repository files are not included.','field-help'),paths);}
  else sandboxBody.append(el('p','Demo uses a generated import test. If Docker runs it, that is real container execution on synthetic input, not real GitHub CI.','field-help'));
  const validate=el('button',state==='not_run'?'Run isolated test comparison':'Run sandbox comparison again','secondary');validate.type='button';
  validate.onclick=async()=>{validate.disabled=true;setupOutput.textContent='Checking Docker, loading the snapshot and comparing selected tests…';const approve=$('approveRepair');if(approve)approve.disabled=true;try{showUpdatedRun(run,await api('/api/runs/'+encodeURIComponent(run.id)+'/sandbox',{files:paths.value.split(/\r?\n/).map(p=>p.trim()).filter(Boolean)}));}catch(error){setupOutput.textContent=error.message;}finally{validate.disabled=false;const button=$('approveRepair');if(button)button.disabled=(!['not_run','unavailable','passed'].includes(current?.sandbox?.state||'not_run'))||(!!backendStatus?.sandbox_required&&current?.sandbox?.state!=='passed');}};
  sandboxBody.append(validate);
 }
 if(run.mode==='live'&&run.status==='awaiting approval'){
  const required=!!backendStatus?.sandbox_required;
  $('approval').prepend(el('p',state==='passed'?'Selected snapshot tests failed before the patch and passed afterwards. Verify full CI after publishing.':required?'Sandbox pass is required before publishing this patch.':'Sandbox has not verified a failing-to-passing test comparison. Publication remains a separate reviewed action.','notice'));
  if($('approveRepair'))$('approveRepair').disabled=!['not_run','unavailable','passed'].includes(state)||(required&&state!=='passed');
 }
};
