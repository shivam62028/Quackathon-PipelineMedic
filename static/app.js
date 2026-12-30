const $=id=>document.getElementById(id);let mode='demo',current=null,routes={};
try{routes=JSON.parse(localStorage.getItem('pm-routes')||'{}')}catch{}
routes.searchCode ||= 'async () => ({github: await produck.search("Actions workflow logs repository contents",{provider:"github",limit:3}),osv: await produck.search("package version vulnerabilities",{provider:"osv",limit:3})})';
const fields=['searchCode','logsCode','fileCode','serviceName','serviceCode'];fields.forEach(k=>$(k).value=routes[k]||'');
const el=(tag,txt,cls)=>{const e=document.createElement(tag);e.textContent=txt;if(cls)e.className=cls;return e};
function toast(t){$('toast').textContent=t;$('toast').style.display='block';setTimeout(()=>$('toast').style.display='none',4500)}
async function api(path,body){
 let r;try{r=await fetch(path,body===undefined?{}:{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)})}
 catch(e){$('connection').textContent='Backend unreachable';throw Error('Cannot reach the PipelineMedic backend. Start the server on port 8067, then reload http://127.0.0.1:8067.');}
 const raw=await r.text();let data;try{data=JSON.parse(raw)}catch{throw Error('Backend returned an unexpected response (HTTP '+r.status+'). Open the app through http://127.0.0.1:8067.');}
 if(!r.ok)throw Error(typeof data.detail==='string'?data.detail:JSON.stringify(data.detail));return data;
}

function tab(name){
 const headings={overview:['Repair console','Get your builds back on track.','Find the cause. Review the fix. Ship with confidence.'],routes:['Integrations','One connection. A clearer picture.','Connect Produck and verify the services behind your repairs.'],history:['Run history','Every investigation, in one place.','Revisit evidence, proposed patches, and publication results.']};
 const h=headings[name];if(h){$('breadcrumb').textContent=h[0];$('pageTitle').textContent=h[1];$('pageDescription').textContent=h[2];}
document.querySelectorAll('.tab').forEach(e=>e.hidden=e.id!==name);document.querySelectorAll('.navitem').forEach(e=>e.classList.toggle('active',e.dataset.tab===name));document.querySelectorAll('.navitem').forEach(e=>e.setAttribute('aria-current',e.dataset.tab===name?'page':'false'));if(name==='history')refresh()}
document.querySelectorAll('[data-tab]').forEach(e=>e.onclick=()=>tab(e.dataset.tab));document.querySelectorAll('[data-go]').forEach(e=>e.onclick=()=>tab(e.dataset.go));
document.querySelectorAll('.mode').forEach(e=>e.onclick=()=>{mode=e.dataset.mode;document.querySelectorAll('.mode').forEach(n=>n.classList.toggle('selected',n===e));$('liveDetails').hidden=mode!=='live';$('demoOptions').hidden=mode!=='demo';$('modeStat').textContent=mode==='live'?'Live':'Demo';$('modeNotice').textContent=mode==='demo'?'Simulation mode. Uses sample logs; no external API calls.':'Live mode discovers GitHub and OSV routes through Produck.';if(mode==='live'&&$('repo').value==='demo/python-api')$('repo').value='';});
function render(run){current=run;$('runBadge').textContent=run.mode.toUpperCase()+' · '+run.status.toUpperCase();let t=$('trace');t.className='timeline';t.replaceChildren();for(const s of run.trace){let row=el('div','', 'step '+s.status),bullet=el('div',s.status==='failed'?'×':s.status==='ok'?'✓':'•','bullet'),info=el('div','');info.append(el('b',s.stage),el('small',s.detail));row.append(bullet,info,el('div',s.elapsed_ms==null?s.time:s.elapsed_ms+' ms','time'));t.append(row)}
 const d=$('diagnosis');d.className='';d.replaceChildren();$('diagTag').textContent=run.diagnosis?.eligible?'PATCH READY':'NO PATCH';if(run.diagnosis){d.append(el('h3',run.diagnosis.category),el('p',run.diagnosis.reason,'muted'));if(run.diagnosis.diff){const p=el('pre','','code');run.diagnosis.diff.split('\n').forEach(l=>p.append(el('span',l,'diffline '+(l.startsWith('+')?'plus':l.startsWith('-')?'minus':''))));d.append(p)}}
 if(run.logs){const details=document.createElement('details');details.append(el('summary','View CI log evidence'),el('pre',run.logs,'code'));d.append(details)}
 if(run.discovery_evidence){d.append(el('h3','Search evidence'),el('pre',run.discovery_evidence,'code'))} if(run.second_service_evidence){d.append(el('h3','Additional service evidence'),el('pre',run.second_service_evidence,'code'))}
 let a=$('approval');a.replaceChildren();if(run.mode!=='live'){a.append(el('div','Demo only. No external writes performed.','notice'));return}
 if(run.status==='awaiting approval'){a.append(el('div','Static validation passed. Actual CI tests must still run after publication.','notice'));const label=el('label',run.github_evidence?'Built-in GitHub repair flow: branch, commit, pull request':'Reviewed repair route code');const code=document.createElement('textarea');code.placeholder='Verified write snippet: {{repo}}, {{branch}}, {{file_path}}, {{patched}}, {{reason}}';a.append(label);if(!run.github_evidence)a.append(code);const check=document.createElement('input');check.type='checkbox';check.id='ack';const c=el('div','','check');const lab=el('label','I reviewed the exact route and authorize an isolated repair branch/PR.');lab.htmlFor='ack';c.append(check,lab);a.append(c);const b=el('button','Submit reviewed repair','primary');b.onclick=async()=>{if(!check.checked||(!run.github_evidence&&!code.value.trim()))return toast('Review route and check approval first.');b.disabled=true;try{render(await api('/api/runs/'+run.id+'/repair',{code:code.value,approved:true}));refresh()}catch(e){toast(e.message);b.disabled=false}};a.append(b)}
 else a.append(el('div',run.status,'notice'));if(run.write_receipt)a.append(el('pre',run.write_receipt,'code'));
}
$('scenario').onchange=()=>{$('path').value=$('scenario').value==='dependency'?'requirements.txt':'.github/workflows/ci.yml'};
$('runForm').onsubmit=async e=>{e.preventDefault();const b=$('start');b.disabled=true;b.textContent='Investigating…';try{render(await api('/api/runs',{mode,scenario:$('scenario').value,simulate_recovery:$('simulateRecovery').checked,search_code:'',repo:$('repo').value,run_id:$('runid').value,file_path:$('path').value,logs_code:'',file_code:'',second_service_name:'',second_service_code:''}));await refresh()}catch(err){toast(err.message)}finally{b.disabled=false;b.textContent='▶ Inspect failure'}};
$('checkTools').onclick=async()=>{try{$('toolsOutput').textContent='Connecting…';let r=await api('/api/tools');$('toolsOutput').textContent=JSON.stringify(r,null,2);$('connection').textContent='● MCP connection verified';$('connection').style.color='#47d7b0'}catch(e){$('toolsOutput').textContent=e.message;toast(e.message)}};
$('discover').onclick=async()=>{try{$('discoverOutput').textContent='Searching…';let r=await api('/api/discover',{code:$('searchCode').value});$('discoverOutput').textContent=r.result}catch(e){$('discoverOutput').textContent=e.message}};
$('saveRoutes').onclick=()=>{fields.forEach(k=>routes[k]=$(k).value);localStorage.setItem('pm-routes',JSON.stringify(routes));$('routeStatus').textContent=' Saved in this browser. No credentials stored.';toast('Route bindings saved')};
async function refresh(){try{const list=await api('/api/runs');$('total').textContent=list.length;$('proposals').textContent=list.filter(r=>r.diagnosis?.eligible).length;$('submitted').textContent=list.filter(r=>r.status.startsWith('repair submitted')).length;const h=$('historyList');h.replaceChildren();h.className=list.length?'':'empty';if(!list.length)h.textContent='No runs yet.';list.forEach(r=>{const b=el('button','','historybtn');let l=el('div',r.repo+' #'+r.run_id);l.append(el('small',' · '+r.mode+' · '+r.id));b.append(l,el('span',r.status));b.onclick=()=>{render(r);tab('overview')};h.append(b)})}catch(e){toast(e.message)}}
$('refresh').onclick=refresh;api('/api/status').then(r=>{$('connection').textContent=r.key_configured?'● API key loaded · verify router':'● Demo ready · API key missing'}).catch(e=>toast(e.message));refresh();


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
  const r=await api('/api/produck/preflight',{repo});receipts.replaceChildren(el('p','LIVE CHECK — '+r.repo));
  for(const c of r.checks)receipts.append(el('p',(c.ok?'PASS: ':'FAILED: ')+c.name+' — '+c.detail));
  receipts.append(el('p',r.note||'Resolve the connection error and retry.'));
  $('connection').textContent=r.read_ready?'Produck read checks passed — repair verification pending':'Produck integration needs attention';
 }catch(e){receipts.textContent=e.message}finally{verify.disabled=false}
};
setup.append(links,verify,receipts);$('routes').prepend(setup);
const shortcut=el('button','Check Produck connection','secondary');shortcut.type='button';shortcut.onclick=()=>tab('routes');$('liveDetails').prepend(shortcut);
