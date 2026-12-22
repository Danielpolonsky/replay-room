'use strict';
const navPages={inbox:['Incidents','inc'],lineage:['Data lineage','graph'],quality:['Data quality','shield'],records:['Records','table'],lab:['Incident lab','lab'],challenge:['Challenges','cup'],bench:['Benchmarks','bars']};
const tabs={overview:['Overview','grid'],lineage:['Lineage','graph'],sql:['SQL diff','code'],records:['Records','table'],report:['Postmortem','doc']};
const navButton=k=>`<button class="navitem ${page===k||(['overview','sql','report'].includes(page)&&k==='inbox')?'sel':''}" data-page="${k}">${ic(navPages[k][1])}<span>${navPages[k][0]}</span>${k==='inbox'?`<small>${D.cases.length}</small>`:''}</button>`;
const box=(t,body,right='',cl='')=>`<section class="card ${cl}"><div class="between cardhead"><h2>${t}</h2>${right}</div>${body}</section>`;
const legend=(replay=false)=>`<div class="legend"><span>Observed</span><span>Expected</span>${replay?'<span>Replayed</span>':''}</div>`;
function renderShell(){
  $('#side').innerHTML=`<div class="brand"><img src="mark.svg" width="32" alt="">Replay Room</div>
   <button class="company" data-act="workspace"><b>${ic('mount',19)}</b><span>Northstar Supply</span>${ic('down',14)}</button>
   <nav aria-label="Main"><div class="group">Workspace</div>${['inbox','lineage','quality','records'].map(navButton).join('')}
    <div class="group">Explore</div>${['lab','challenge','bench'].map(navButton).join('')}</nav>
    <div class="spacer"></div><button class="navitem" data-act="guide">${ic('book')}<span>Field guide</span></button>
    <div class="user"><b>DP</b><div>Daniel P.<small>Private workspace</small></div>${ic('lock',15)}</div>`;
  const current=challenge?'Challenge':C.id;
  $('#top').innerHTML=`<button class="ico" data-act="menu" aria-label="Toggle sidebar">${ic('panel',19)}</button><span class="sep"></span>
    ${isCase()?`<button class="crumb" data-page="${challenge?'challenge':'inbox'}">${challenge?'Challenges':'Incidents'}</button>${ic('chev',14)}
    <button class="crumb strong" data-act="${challenge?'guess':'switch'}">${current} ${ic('down',13)}</button>`:`<strong>${navPages[page][0]}</strong>`}
    <div class="spacer"></div><button class="search" data-act="search">${ic('search',16)}<span>Search</span><kbd>Ctrl K</kbd></button>
    <button class="ico" data-act="guide" aria-label="Open field guide">${ic('help',20)}</button>`;
}
function title(t,sub='',right=''){
 return `<div class="title between"><div><h1>${t}</h1>${sub?`<div class="subtitle">${sub}</div>`:''}</div>${right}</div>`
}
function caseHead(){
 const deltaText=Math.abs(C.delta)>=.1&&C.title.startsWith(keys[C.metric])?' · '+pct(Math.abs(C.delta)):'';
 const status=reviewed[C.id]?'Reviewed':'Investigating';
 const controls=challenge?`<div class="row">${action('hint','Hint','bolt')}${action('guess','Submit diagnosis','target','primary')}</div>`:
 `<div class="row">${action('replay','Replay pipeline','replay','primary')}</div>`;
 return title(`${C.title}${deltaText} ${severity(C.severity)}`,`<span class="status ${reviewed[C.id]?'done':''}">${challenge?'Challenge active':status}</span><i></i><span>${ic('calendar',15)} Dec 13, 2026</span><i></i><span>${ic('clock',15)} ${C.onset==null?'Daily scan':time(C.onset)+' UTC'}</span><i></i><button data-page="quality">${C.alertCount} alerts</button>`,controls)+
 `<nav class="tabs" aria-label="Incident views">${Object.entries({...tabs,...(page==='quality'?{quality:['Quality','shield']}:{})}).filter(([k])=>!(challenge&&k==='report')).map(([k,[t,i]])=>`<button class="${page===k?'active':''}" data-page="${k}">${ic(i,16)}${t}</button>`).join('')}</nav>`
}
function chartBox(){
 const daily=range==='28', begin=range==='12'?12:0;
 const series=daily?[...D.history,C.profile].map(p=>p[metric]):C.hourly.slice(begin).map(r=>r[metric]);
 const expected=daily?series.map(()=>C.expected[metric]):D.baseHours.slice(begin).map(r=>r[metric]);
 const labels=series.map((_,i)=>daily?(i<15?'Nov '+(16+i):'Dec '+(i-14)):time(i+begin));
 const observed=range==='12'?metric==='conversion'?C.hourly.slice(12).reduce((s,x)=>s+x.orders,0)/C.hourly.slice(12).reduce((s,x)=>s+x.sessions,0):series.reduce((s,x)=>s+x,0):C.profile[metric];
 const base=range==='12'?metric==='conversion'?D.baseHours.slice(12).reduce((s,x)=>s+x.orders,0)/D.baseHours.slice(12).reduce((s,x)=>s+x.sessions,0):expected.reduce((s,x)=>s+x,0):C.expected[metric];
 return `<section class="card mainplot"><div class="between plothead"><div class="metric">
 <div class="metricName">${select('metric',keys,metric,'Business metric')}</div>
 <div class="row amount"><strong>${fmt(metric,observed)}</strong>${base?delta(observed/base-1):''}
 <span class="versus">vs ${fmt(metric,base)} expected</span></div></div>
 <div class="row">${legend()}${select('range',{'24':'24 hours','12':'Last 12 hours','28':'28 days'},range,'Time range')}</div></div>
 ${chart(metric,series,expected,C.onset==null?null:daily?27:C.onset-begin,labels)}
 </section>`
}
function causes(){
 return box(`${ic('target',19)} Root cause analysis`,C.rankings.map((r,i)=>{
 const f=D.faults[r.id];
 return `<button class="candidate ${i===0?'topcause':''}" data-act="evidence" data-id="${r.id}">
 <span class="index">${i+1}</span><div><div class="between"><b>${f.name}</b><em class="${r.score?'hit':''}">${r.score?r.score+'/100':'Low support'}</em></div>${i===0?`<p>${esc(r.reason)}</p>`:`<small>${f.node}</small>`}</div>${ic('chev',15)}</button>`
 }).join(''),`<button class="plain" data-act="scoring">${ic('help',16)} Evidence score</button>`,'causes')
}
function trace(){
 const t=lead(), series=[t];
 for(let i=0;i<5;i++){
  const options=Object.keys(catalog()).filter(n=>catalog()[n].parents.includes(series.at(-1)));
  const next=options.includes('hourly_metrics')?'hourly_metrics':options[0];
  if(!next)break;series.push(next)
 }
 if(t==='raw_ledger')series.push('raw_purchases','fct_orders','hourly_metrics','daily_metrics');

 return box(`${ic('graph',19)} Impact path`, `<div class="path">${series.map((n,i)=>{
  const q=C.quality[n],old=C.beforeQuality[n],diff=q.rows-old.rows,icon=n.startsWith('raw')?'db':n.endsWith('metrics')?'chart':'layers';
  return `<button data-node="${n}" class="pathnode ${i===0?'first':''}"><b>${ic(icon,17)}</b><span>${n}</span><small>${i===0?'Suspected source':n==='daily_metrics'?signed(C.delta)+' vs median':diff?(diff>0?'+':'')+number(diff)+' rows':number(q.rows)+' rows'}</small></button>`
 }).join('')}</div>`, `<button class="plain purple" data-page="lineage">View lineage</button>`,'trace')
}
function overview(){
 return chartBox()+`<div class="pair">${challenge?box(`${ic('target')} Your investigation`,`<div class="pad"><p>Find ${C.level} ${C.level===1?'cause':'causes'} using the observed evidence. Compare the ledger with purchase telemetry and trace the affected models.</p>${action('guess','Select causes','target','primary')}</div>`):causes()}${challenge?box(`${ic('layers')} Evidence`, `<div class="pad"><p>Review ${C.alertCount} alerts and the most affected tables. Rankings and repair outcomes stay hidden until submission.</p>${action('quality','Review checks','shield')}</div>`):trace()}</div>`+
 box(`${ic('pulse')} Metric breakdown`,table(['Metric','Expected','Observed','Difference'],Object.keys(keys).map(k=>[keys[k],fmt(k,C.expected[k],true),fmt(k,C.profile[k],true),signed(C.profile[k]/C.expected[k]-1)])),`<span class="muted">27-day median</span>`)
}
function inbox(){
 return title('Incidents','Independent scenarios on the same commerce day.',action('random','Random case','layers'))+
 box('Case library',`<div id="caseList">${caseList('')}</div>`,`<input id="caseFilter" type="search" placeholder="Filter incidents…" aria-label="Filter incidents">`)
}
function caseList(search){
 const cases=D.cases.filter(c=>(c.id+' '+c.title+' P'+c.severity+' '+c.level+' cause').toLowerCase().includes(search.toLowerCase()));
 return cases.length?table(['Incident','Metric shift','Change','Severity','Alerts','State'],cases.map(c=>[`<button class="plain purple mono" data-case="${c.id}">${c.id}</button>`,`<button class="plain" data-case="${c.id}">${c.title}</button>`,signed(c.delta),severity(c.severity),c.alertCount,reviewed[c.id]?'Reviewed':'Investigating'])):empty('No matching incidents')
}
function quality(){
 return box('Anomaly checks',table(['Check','Expected','Observed','Score','Evidence'],C.alerts.map(a=>[`<code>${a.key}</code>`,fmt(a.key,a.expected,true),fmt(a.key,a.actual,true),number(a.score,1),`<span class="wrap">${esc(a.reason)}</span>`])),`<button class="plain purple" data-act="scoring">How it works</button>`)+
 box('Table health',table(['Table','Rows','Δ rows','Null cells','Duplicates','Lag','Version'],Object.entries(C.quality).map(([k,q])=>[
 `<button class="plain mono purple" data-node="${k}">${k}</button>`,number(q.rows),number(q.rows-C.beforeQuality[k].rows),number(q.nulls),number(q.duplicates),q.lag+' min',`<button class="plain mono" data-sql="${k}">${C.lineage[k]?'Changed':D.catalog[k].version}</button>`])),`<span class="muted">Compared with the clean simulation</span>`)
}
function sqlView(){
 const base=D.catalog[node],cur=catalog()[node],diff=base.sql!==cur.sql;
 const paint=(v,other,cls)=>v.split('\n').map((l,i)=>`<div class="${other.split('\n').includes(l)?'':cls}"><span>${i+1}</span>${esc(l).replace(/\b(SELECT|AS|FROM|WHERE|LEFT|JOIN|ON|IN|NOT|AND|ORDER|GROUP|BY|WITH|SUM|COUNT|USING|DISTINCT|COALESCE|RECURSIVE|UNION|ALL)\b/g,'<b>$1</b>')}</div>`).join('');
 return box('SQL comparison',`<div class="compare"><section><h3>Reference <code>${base.version}</code></h3><pre>${paint(base.sql,cur.sql,'del')}</pre></section><section><h3>Incident <code>${cur.version}</code></h3><pre>${paint(cur.sql,base.sql,'add')}</pre></section></div>
 <div class="pad"><p>${diff?'The incident contains a revised query.':C.lineage[node]?'The query stayed the same. Observed storage types changed.':'The same query ran on both snapshots.'} ${esc(cur.description)}</p>
 ${action('copy','Copy incident SQL','copy')} ${action('viewRecords','Inspect records','table')}</div>`,nodePicker())+
 box('Version history',table(['Version','Change'],cur.versions.map(v=>[v.id,esc(v.summary)])))
}
function recordView(){
 return box('Record comparison',`<div class="toolbar"><input type="search" id="recordFilter" placeholder="Find a value or ID…" aria-label="Search records"><label><input type="checkbox" id="changed"> Changes only</label><span class="muted">Up to 22 keys, prioritizing differences</span></div><div id="recordRows">${recordRows()}</div>`,nodePicker())
}
function recordRows(filter=false){
 const cols=D.catalog[node].columns.map(c=>c.name);
 const q=filter?$('#recordFilter').value.toLowerCase():'';
 const items=C.records[node].map((pair,i)=>{
 const l=pair.before[0],r=pair.after[0],flag=!l?'Added':!r?'Missing':pair.after.length>1?'Duplicate':JSON.stringify(l)!==JSON.stringify(r)?'Changed':'Same';
 if((filter&&flag==='Same'&&$('#changed')?.checked)||!JSON.stringify(pair).toLowerCase().includes(q))return null;
 return [`<button class="plain purple" data-record="${i}">${flag}${ic('search',14)}</button>`,...cols.map(k=>`<span class="${l?.[k]!==r?.[k]?'diffval':''}">${esc((r||l)[k]??'NULL')}</span>`)]
 }).filter(Boolean);
 return items.length?table(['Compare',...cols],items):empty('No matching records in this sample')
}
function recordModal(i){
 const pair=C.records[node][i],cols=D.catalog[node].columns.map(c=>c.name);
 const cell=(arr,k)=>arr.length?arr.map(r=>esc(r[k]??'NULL')).join(', '):'—';
 modal('Record detail',`<p><code>${node}</code> · ${pair.before.length} reference rows · ${pair.after.length} observed</p>`+table(['Column','Reference','Observed'],cols.map(k=>[k,cell(pair.before,k),`<span class="${cell(pair.before,k)!==cell(pair.after,k)?'diffval':''}">${cell(pair.after,k)}</span>`]))+`<div class="pad">${action('traceNode','Explore dependencies','graph')}</div>`,true)
}
function preview(id){
 const p=C.previews[id],group=id.split('+'),behavior=group.some(k=>D.faults[k].kind==='Behavior');
 const opts=Object.fromEntries(Object.keys(C.previews).map(k=>[k,k.includes('+')?'Combined intervention':D.faults[k].name]));
 const metricList=Object.keys(keys).map(k=>[keys[k],fmt(k,C.profile[k],true),fmt(k,p.profile[k],true),fmt(k,D.clean[k],true)]);
 modal('Replay pipeline',`<div class="between">${select('intervention',opts,id,'Intervention')}<span class="tag">${behavior?'What-if scenario':'Repair preview'}</span></div>
 <p>${group.map(k=>D.faults[k].fix).join(' ')} ${behavior?'Behavioral changes are counterfactuals. No customer actions are reversed.':''}</p>
 <div class="between"><strong>${keys[metric]}</strong>${legend(true)}</div>
 ${chart(metric,C.hourly.map(x=>x[metric]),D.baseHours.map(x=>x[metric]),null,C.hourly.map(x=>time(x.hour)),'preview',p.hourly.map(x=>x[metric]))}
 ${table(['Metric','Observed','Replayed','Clean simulation'],metricList)}
 <p>SQLite rebuilt ${p.stages.length} models. ${p.remaining} of the monitored checks are above threshold after replay.</p>
 <div class="chips">${p.stages.map(t=>`<code>${t}</code>`).join('')}</div>
 <div class="between footer"><small>Recorded SQL replay · No writes to source data</small>${action('close','Done','check','primary')}</div>`,true)
}
function evidence(id){
 const r=C.rankings.find(r=>r.id===id),f=D.faults[id],p=C.previews[id];
 modal('Candidate evidence',`<div class="between"><span class="tag">${f.kind}</span><b>${r.score}/100</b></div><h3>${f.name}</h3><p>${esc(r.reason)}</p>
 <p>Tested intervention for <code>${f.node}</code></p><p>${f.fix}</p>
 <p>Replay removed ${pct(r.gain)} of this candidate’s signature. ${r.score?'The signal supports this explanation.':'Evidence did not meet the support threshold.'}</p>
 <div class="row">${action('showReplay','View replay','replay','primary',`data-id="${id}"`)}<button class="btn" data-node="${f.node}">View lineage</button></div>`)
}
function postmortem(){
 const g=Object.keys(C.previews).find(k=>k.includes('+'))||C.rankings[0]?.id, p=C.previews[g];
 const status=reviewed[C.id]?'Reviewed':'Draft';
 const sections=[
 ['Summary',`On Dec 13, 2026, the ${keys[C.metric].toLowerCase()} monitor recorded ${fmt(C.metric,C.profile[C.metric],true)} against a historical median of ${fmt(C.metric,C.expected[C.metric],true)}. ${C.alertCount} checks crossed their thresholds. These estimates describe a synthetic reporting incident.`],
 ['Timeline',`${C.onset!=null?time(C.onset)+' UTC was the estimated beginning of the strongest detectable window.':'The scan did not resolve an hourly onset.'} At day close the detector compared 24 buckets with the prior 27 days. The investigation ranked ${C.rankings.length} hypotheses and tested them on isolated branches.`],
 ['Likely causes',risk().map(r=>D.faults[r.id].name+'. '+r.reason).join(' ')||'No strong signal. Escalate for manual inspection.'],
 ['Impact and recovery',p?`The ${g.includes('+')?'combined':'leading'} intervention moves reported net revenue from ${fmt('revenue',C.profile.revenue,true)} to ${fmt('revenue',p.profile.revenue,true)}. The clean simulation recorded ${fmt('revenue',D.clean.revenue,true)}. ${p.remaining} checks remain above threshold. A difference in reported revenue is not proof of lost sales.`:'No supported repair found.'],
 ['Next actions',risk().map(r=>D.faults[r.id].fix).join(' ')+' Analytics engineering should reconcile the next full window with independent settlements and add a regression test for each confirmed failure. Behavioral scenarios require commercial review.']
 ];
 reportText=`# ${C.id} · ${C.title} · ${status}\n\nNorthstar Supply | Fictional retrospective\n\n`+sections.map(([h,p])=>`## ${h}\n\n${p}`).join('\n\n');
 return box('Incident postmortem',`<article class="pad prose">${sections.map(([h,p])=>`<h3>${h}</h3><p>${esc(p)}</p>`).join('')}</article>`,`<div class="row">${action('review',reviewed[C.id]?'Reopen':'Mark reviewed','check')}${action('saveReport','Export','download','primary')}</div>`)
}
function challengeView(){
 return title('Challenges','Diagnose hidden failures without seeing the rankings.',action('play','Start challenge','play','primary'))+
 `<div class="tiles">${['Single cause','Two causes','Three causes'].map((k,i)=>{
 const all=D.cases.filter(c=>c.level===i+1);
 return `<section class="card pick"><b>${ic(['target','layers','bolt'][i],22)}</b><h2>${k}</h2><p>${all.filter(c=>solved[c.id]).length} of ${all.length} solved</p>${action('play','Investigate','search','',`data-level="${i+1}"`)}</section>`}).join('')}</div>`+
 box('Investigation rules',`<div class="pad prose"><p>Check the business metrics, compare SQL, inspect records and review data quality. Submit a set of causes. You get an explanation after your attempt and can retry any case.</p><p>The challenge hides answers in the interface. Progress stays in this browser. The evidence bundles contain the answers, so this is an open-book exercise.</p></div>`)
}
function benchmarks(){
 const b=D.bench,s=b.overall,r=s.enhanced;
 return title('Benchmarks',`Seed ${b.config.seed} · ${s.incidents} injected incidents · ${s.controls} clean controls`,`<a class="btn" href="runs.csv" download>${ic('download',16)} Runs CSV</a>`)+
 `<div class="tiles">${tile('Detection recall',pct(s.detection_rate),`${s.tp} of ${s.incidents} incidents`)}${tile('False alarms',s.fp,`Across ${s.controls} clean days`)}${tile('All causes in top 3',pct(r.all_at_3),`${r.complete_cases} complete cases`)}</div>`+
 box('Ranking by incident complexity',table(['Faults','Cases','Baseline · all @ 3','Replay · all @ 3','Recall @ 3','MRR','Median time'],['single','pair','triple'].map((k,i)=>{
 const st=b.strata[k];return [i+1,st.runs,pct(st.baseline.all_at_3),pct(st.enhanced.all_at_3),pct(st.enhanced.micro_recall_at_3),number(st.enhanced.mrr,3),number(st.diagnosis_ms.median,1)+' ms']}))+
 `<div class="pad prose"><p>The baseline reads reported metrics and individual checks. The replay ranker compares settlement coverage across cohorts, probes order SQL and reruns up to three interventions. MRR measures the reciprocal rank of the first correct cause. Recall counts recovered labels across all injections.</p></div>`)+
 box('Computational cost',`<div class="pad prose"><p>${number(s.replays)} SQL replays rebuilt ${number(s.models_rebuilt)} downstream models. Incident diagnosis took ${number(b.incidents.diagnosis_ms.median,1)} ms at the median and ${number(b.incidents.diagnosis_ms.p95,1)} ms at the 95th percentile. Full benchmark time was ${number(b.config.wall_seconds,1)} seconds, including data generation. CPU time was ${number(b.config.cpu_seconds,1)} seconds.</p>
 <p>All tests use synthetic data with known fault families and ${number(b.config.sessions_per_day)} target sessions per day. Four effects can be erased by other faults. The test uses a separate seed on the same scenario design. Production accuracy is unknown.</p><a class="plain purple" href="summary.json" download>Download benchmark summary</a></div>`)
}

