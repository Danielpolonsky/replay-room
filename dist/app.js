'use strict';
let D,C,page='overview',metric='revenue',range='24',node='raw_purchases',challenge=false,reportText='',serial=0;
const localGet=k=>{try{return JSON.parse(localStorage.getItem('rr.'+k))||{}}catch{return {}}};
const persist=(k,v)=>{try{localStorage.setItem('rr.'+k,JSON.stringify(v))}catch{toast('Browser storage unavailable. Progress will last for this tab.')}};
const reviewed=localGet('closed'),solved=localGet('solved');
const loadJSON=async path=>{const r=await fetch(path);if(!r.ok)throw new Error('Could not load '+path);return r.json()};
const isCase=()=>['overview','lineage','quality','records','sql','report'].includes(page);
const close=()=>$('#modal').close();
function saveText(content,name){
 const url=URL.createObjectURL(new Blob([content],{type:'text/markdown;charset=utf-8'})),a=document.createElement('a');
 a.href=url;a.download=name;a.click();setTimeout(()=>URL.revokeObjectURL(url),2000);
}
function navigate(p,n){
 const hash='#/'+C.id+'/'+p+(n?'/'+n:'')+(challenge&&!['challenge','inbox','lab','bench'].includes(p)?'?challenge':'');
 if(hash===location.hash)route();else location.hash=hash
}
function openCase(id,play=false){location.hash='#/'+id+'/overview'+(play?'?challenge':'')}
async function route(){
 const count=++serial;close();
 const path=location.hash.split('?')[0].split('/'),id=D.cases.find(c=>c.id===path[1])?.id||D.cases[0].id;
 const p=Object.hasOwn({...navPages,...tabs},path[2])?path[2]:'overview';
 const mode=location.hash.endsWith('?challenge')&&!['challenge','inbox','lab','bench'].includes(p);
 document.body.classList.remove('menu');
 try{
  const c=C?.id===id?C:await loadJSON(`cases/${id}.json`);
  if(p==='lab'&&!D.lab)D.lab=await loadJSON('lab.json');
  if(p==='bench'&&!D.bench)D.bench=await loadJSON('summary.json');
  if(count!==serial)return;
  if(C!==c||challenge!==mode){metric=c.metric;range='24'}
  C=c;challenge=mode;page=challenge&&p==='report'?'overview':p;
  node=Object.hasOwn(D.catalog,path[3])?path[3]:challenge?'daily_metrics':page==='sql'?Object.keys(C.overrides)[0]||'fct_orders':lead();
  draw();window.scrollTo(0,0)
 }catch(err){fail(err)}
}
function draw(){
 renderShell();
 document.title='Replay Room · '+(isCase()?C.id:navPages[page][0]);
 let main=$('#main');main.className=page;
 let html=(isCase()?caseHead():'');
 if(page==='lineage')html+='<div id="lineage"></div>';
 if(page==='lab')html+=title('Incident lab','Combine failures on a clean day and compare repairs.')+'<div id="sandbox"></div>';
 const fn={overview,inbox,quality,sql:sqlView,records:recordView,report:postmortem,challenge:challengeView,bench:benchmarks}[page];
 main.innerHTML=html+(fn?fn():'');
 if(page==='lineage')window.drawLineage($('#lineage'),{...C,focus:node},D.catalog,navigate);
 if(page==='lab')window.drawLab($('#sandbox'),D);
}
function guide(){
 modal('Field guide',`<article class="prose"><h3>Start with the shift</h3><p>Northstar Supply is a fictional storefront. Each incident is an alternative version of Dec 13, 2026. Select a metric on the chart and hover over the lines for hourly readings. Shift markers estimate onset from the strongest unusual window.</p>
 <h3>Trace the discrepancy</h3><p>Compare raw purchases with settlement records, then inspect order joins, refund logic and metric rollups. The Lineage tab follows individual columns. The Records tab pairs changed samples with a clean simulation.</p>
 <h3>Test the diagnosis</h3><p>Replay pipeline opens results from SQL interventions on isolated copies. Each repair changes only selected inputs and their downstream models. The Incident lab recomputes new combinations locally in JavaScript.</p>
 <h3>Try the look-alikes</h3><p>Three incidents report the same revenue. Use the ledger and model versions to distinguish the causes.</p><div class="row">${['INC-1041','INC-1034','INC-1014'].map(k=>`<button class="btn" data-case="${k}">${k}</button>`).join('')}</div>
 <h3>Shortcuts</h3><p>Ctrl K opens search. Esc closes a dialog. Focus a chart and use the left and right keys to inspect values.</p></article>`,true)
}
function filterOptions(q=''){
 const options=Object.entries(navPages).filter(([,v])=>v[0].toLowerCase().includes(q)).map(([k,[t,i]])=>`<button class="result" data-page="${k}">${ic(i)}${t}</button>`);
 const tables=Object.keys(D.catalog).filter(k=>k.includes(q)).map(k=>`<button class="result" data-node="${k}">${ic('db')}<code>${k}</code></button>`);
 const cases=D.cases.filter(c=>(c.id+' '+c.title).toLowerCase().includes(q)).map(c=>`<button class="result" data-case="${c.id}"><code>${c.id}</code>${c.title} · ${signed(c.delta)}</button>`);
 return [...(q?[...options,...tables,...cases]:[...cases.slice(0,5),...options,...tables,...cases.slice(5)])].join('')||empty('No matches')
}
function search(){
 modal('Search workspace',`<input id="query" type="search" placeholder="Incident, table, or page" aria-label="Search" autocomplete="off"><div class="results" id="matches">${filterOptions()}</div>`);
 $('#query').focus()
}
function guess(){
 modal('Submit diagnosis',`<p>Choose ${C.level} ${C.level===1?'cause':'causes'} for ${C.id}. Compare evidence before submitting.</p><div class="answers">${Object.entries(D.faults).sort((a,b)=>a[1].name.localeCompare(b[1].name)).map(([id,f])=>`<label><input type="checkbox" value="${id}">${f.name}</label>`).join('')}</div><div class="between footer"><span id="total">0 selected</span>${action('submit','Check diagnosis','check','primary')}</div>`,true)
}
function submit(){
 const guesses=$$('.answers input:checked').map(e=>e.value);
 if(guesses.length!==C.level){ $('#total').textContent='Choose exactly '+C.level+' cause'+(C.level>1?'s':'');return; }
 const count=guesses.filter(k=>C.truth.includes(k)).length,won=count===C.level;
 if(won){solved[C.id]=true;persist('solved',solved)}
 modal(won?'Case solved':`${count} of ${C.level} causes matched`, `<p>${won?'You identified the complete set of injected causes.':'Review the injected causes and compare your reasoning with the replay.'}</p>${C.truth.map(k=>`<h3>${D.faults[k].name}</h3><p>${esc(C.rankings.find(r=>r.id===k)?.reason||D.faults[k].fix)}</p>`).join('')}<div class="row">${action('reveal','Review diagnosis','search')}${action('play','Next case','play','primary')}</div>`)
}
function handle(a,t){
 switch(a){
  case 'menu':document.body.classList.toggle(innerWidth<900?'menu':'compact');break;
  case 'close':close();break;
  case 'guide':guide();break;
  case 'search':case 'switch':search();break;
  case 'workspace':modal('Northstar Supply',`<p>Private simulation · 28 days · UTC · Seed ${D.seed}</p>`+table(['Source','Rows'],Object.entries(D.counts).map(([k,v])=>[k,number(v)]))+`<p>Each scenario branches from the same final day. The first 27 days provide the monitoring history.</p>`);break;
  case 'scoring':modal('Reading the evidence',`<article class="prose"><h3>Alert scores</h3><p>Daily values are compared with the prior 27 days using robust dispersion and minimum noise estimates. A score of 4 triggers a check. Duplicate keys and other broken contracts have a separate presence test.</p><h3>Candidate scores</h3><p>Each score from 0 to 100 summarizes the strength of a matching pattern and how much its residual falls after one SQL intervention. Weak results below 35 are excluded. These scores are heuristic and do not estimate probabilities.</p><h3>Severity</h3><p>P1 marks an absolute metric change above 18%, P2 above 8%, and P3 smaller changes. Compensating failures can hide behind a P3.</p></article>`);break;
  case 'replay':preview(Object.keys(C.previews).find(k=>k.includes('+'))||C.rankings[0].id);break;
  case 'evidence':evidence(t.dataset.id);break;
  case 'showReplay':preview(t.dataset.id);break;
  case 'viewRecords':navigate('records',node);break;
  case 'traceNode':navigate('lineage',node);break;
  case 'quality':navigate('quality');break;
  case 'copy':navigator.clipboard?.writeText(catalog()[node].sql).then(()=>toast('SQL copied'),()=>modal('Select SQL to copy',`<textarea readonly>${esc(catalog()[node].sql)}</textarea>`))||modal('Select SQL to copy',`<textarea readonly>${esc(catalog()[node].sql)}</textarea>`);break;
  case 'saveReport':saveText(reportText,C.id+'-postmortem.md');break;
  case 'review':reviewed[C.id]=!reviewed[C.id];persist('closed',reviewed);draw();toast(reviewed[C.id]?'Marked as reviewed':'Reopened');break;
  case 'guess':guess();break;
  case 'submit':submit();break;
  case 'hint':modal('Investigation hint',`<p>Start with <code>${lead()}</code>. Compare counts, key uniqueness, and changes in field types. Check the ledger before assuming that customer demand changed.</p><button class="btn" data-node="${lead()}">Inspect lineage</button>`);break;
  case 'reveal':openCase(C.id);break;
  case 'play':case 'random':{
    close();const level=+t.dataset.level;
    let all=D.cases.filter(c=>(!level||c.level===level)&&c.id!==C.id);
    let pool=all.filter(c=>!solved[c.id]);if(!pool.length)pool=all;
    openCase(pool[Math.floor(Math.random()*pool.length)].id,a==='play');break;
  }
 }
}
document.addEventListener('click',e=>{
 const t=e.target.closest('button');if(!t||t.closest('#lineage,#sandbox'))return;
 const d=t.dataset;
 if(d.page)navigate(d.page);
 else if(d.case)openCase(d.case);
 else if(d.node)navigate('lineage',d.node);
 else if(d.sql)navigate('sql',d.sql);
 else if(d.record!=null)recordModal(+d.record);
 else if(d.act)handle(d.act,t)
});
document.addEventListener('input',e=>{
 const t=e.target;
 if(t.id==='caseFilter')$('#caseList').innerHTML=caseList(t.value);
 if(t.id==='query')$('#matches').innerHTML=filterOptions(t.value.toLowerCase());
 if(['recordFilter','changed'].includes(t.id))$('#recordRows').innerHTML=recordRows(true);
 if(t.closest('.answers'))$('#total').textContent=$$('.answers input:checked').length+' selected'
});
document.addEventListener('change',e=>{
 const t=e.target;
 if(t.id==='node')navigate(page,t.value);
 if(t.id==='metric'||t.id==='range'){
  if(t.id==='metric')metric=t.value;else range=t.value;
  $('.mainplot').outerHTML=chartBox();$('#'+t.id).focus()
 }
 if(t.id==='intervention')preview(t.value)
});
document.addEventListener('keydown',e=>{
 if(e.key==='Escape')document.body.classList.remove('menu');
 if(e.key==='Enter'&&e.target.id==='query')$('#matches button')?.click();
 if((e.ctrlKey||e.metaKey)&&e.key.toLowerCase()==='k'&&C){e.preventDefault();search()}
});
function fail(err){$('#main').innerHTML=`<section class="card pad"><h2>Unable to open this view</h2><p>${esc(err.message)}</p><a href="./">Return to the investigation</a></section>`}
loadJSON('data.json').then(data=>{D=data;window.addEventListener('hashchange',route);route()}).catch(fail)

