'use strict';
const $=s=>document.querySelector(s), $$=s=>[...document.querySelectorAll(s)];
const icons={
inc:'M4 4h16v16H4z M4 13h4l2 3h4l2-3h4',alerts:'M12 3 2 20h20L12 3z M12 9v4 M12 16v.1',
pulse:'M2 12h5l3-9 4 18 3-9h5',chart:'M3 4v16h18M7 15l4-5 4 2 6-7',
graph:'M3 3h7v6H3z M14 15h7v6h-7z M3 15h7v6H3z M6.5 9v6 M6.5 12h11v3',
check:'M5 12l4 4L19 6',shield:'M12 2 4 5v6q0 7 8 11 8-4 8-11V5z M8 11l3 3 5-5',
lab:'M8 3h8M10 3v7L4 19q-1 2 2 2h12q3 0 2-2l-6-9V3M7 15h10',
cup:'M7 3h10v5c0 5-2 7-5 7s-5-2-5-7z M7 5H3q0 6 5 6m9-6h4q0 6-5 6M12 15v5M8 21h8',
bars:'M4 19V9m6 10V4m6 15v-7M2 21h19',book:'M12 6c-3-2-7-2-10-1v14c4-1 7-1 10 1 3-2 6-2 10-1V5c-3-1-7-1-10 1v14',
search:'M17 10a7 7 0 1 1-14 0 7 7 0 1 1 14 0z M15.5 15.5 21 21',
grid:'M3 3h7v7H3zM14 3h7v7h-7zM3 14h7v7H3zM14 14h7v7h-7z',
table:'M3 4h18v16H3zM3 9h18M3 15h18M9 9v11',code:'M7 7l-5 5 5 5m10-10 5 5-5 5M14 4l-4 16',
doc:'M5 3h10l4 4v14H5z M14 3v5h5 M9 12h6M9 16h6',chev:'M9 6l6 6-6 6',down:'M6 9l6 6 6-6',
play:'M7 4l13 8-13 8z',replay:'M4 9A9 9 0 1 1 3.5 15M4 4v5h5M10 9l5 3-5 3Z',
clock:'M21 12a9 9 0 1 1-18 0 9 9 0 1 1 18 0z M12 7v5l3 2',calendar:'M4 5h16v16H4zM4 10h16M8 3v4m8-4v4',
db:'M3 6c0-5 18-5 18 0S3 11 3 6v12c0 5 18 5 18 0V6M3 12c0 5 18 5 18 0',
panel:'M3 4h18v16H3z M9 4v16',menu:'M3 5h18M3 12h18M3 19h18',
help:'M22 12a10 10 0 1 1-20 0 10 10 0 1 1 20 0z M9.5 9a2.5 2.5 0 1 1 4 2c-1.5 1-1.5 1-1.5 2.5M12 17v.1',
close:'M6 6l12 12M6 18 18 6',layers:'M2 7l10-5 10 5-10 5zM2 12l10 5 10-5M2 17l10 5 10-5',
bolt:'M14 2 4 14h7l-1 8 10-12h-7z',target:'M21 12a9 9 0 1 1-9-9M16 12a4 4 0 1 1-4-4M12 12l9-9m-4 0v4h4',
dot:'M12 4a8 8 0 1 1 0 16 8 8 0 1 1 0-16 M12 8v5m0 3v.01',
flag:'M5 21V4c6-4 9 4 15 0v11c-6 4-10-4-15 0',
copy:'M9 8h12v13H9zM5 16H3V3h12v2',download:'M12 3v12m-5-5 5 5 5-5M4 16v5h16v-5',
filter:'M3 5h18M6 12h12M9 19h6',mount:'M2 19 10 5l4 7 3-5 6 12H2z',
pin:'M8 3h8l-1 8 4 4H5l4-4z M12 15v7',folder:'M2 6h7l2 3h11v11H2z',
lock:'M5 10h14v11H5z M8 10V7a4 4 0 0 1 8 0v3',rise:'M3 18l7-8 4 4 7-9m0 0v7m0-7h-7',fall:'M3 6l7 8 4-4 7 9m0 0v-7m0 7h-7',
history:'M4 9a9 9 0 1 1 0 7M4 4v5h5M12 7v5l4 2',wallet:'M3 7h18v13H3V6l15-3v4M21 12h-6v4h6'
};
const ic=(i,n=18)=>`<svg aria-hidden="true" width="${n}" height="${n}" viewBox="0 0 24 24" fill="${i==='play'?'currentColor':'none'}" stroke="currentColor" stroke-width="1.75" stroke-linecap="round" stroke-linejoin="round"><path d="${icons[i]||icons.dot}"/></svg>`;
const esc=v=>String(v??'').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
const number=(v,p=0)=>Number(v).toLocaleString('en-US',{maximumFractionDigits:p,minimumFractionDigits:p});
const pct=(v,p=1)=>(v*100).toFixed(p)+'%', signed=v=>(v>0?'+':'')+pct(v);
const keys={revenue:'Net revenue',orders:'Orders',conversion:'Conversion rate',sessions:'Sessions',impressions:'Impressions',refunds:'Refunds'};
const fmt=(k,v,precise=false)=>v==null?'—':/conversion|_rate|_share|variant_b/.test(k)?pct(v,2):/revenue|aov/.test(k)?'$'+number(v,precise?2:0):number(v,Number.isInteger(v)?0:2);
const time=h=>String(h).padStart(2,'0')+':00';
const action=(a,t,i,cls='',more='')=>`<button class="btn ${cls}" data-act="${a}" ${more}>${i?ic(i,16):''}${t}</button>`;
const opt=(value,label,v)=>`<option value="${esc(value)}" ${value===v?'selected':''}>${esc(label)}</option>`;
const select=(id,options,v,label)=>`<select id="${id}" aria-label="${label}">${Object.entries(options).map(([k,name])=>opt(k,name,v)).join('')}</select>`;
const empty=t=>`<div class="waiting">${esc(t)}</div>`;
const tile=(label,value,sub='')=>`<div class="tile"><span>${label}</span><strong>${value}</strong><small>${sub}</small></div>`;
const delta=(v)=>`<span class="delta">${ic(v>0?'rise':'fall',15)}${signed(v)}</span>`;
const table=(head,rows)=>`<div class="scroll"><table class="tbl"><thead><tr>${head.map(x=>`<th>${x}</th>`).join('')}</tr></thead><tbody>${rows.map(row=>`<tr>${row.map(x=>`<td>${x}</td>`).join('')}</tr>`).join('')}</tbody></table></div>`;
const severity=v=>`<span class="sev s${v}"><i></i>P${v}</span>`;
const catalog=()=>({...D.catalog,...C.lineage});
const risk=()=>C.rankings.filter(x=>x.score>0);
const lead=()=>D.faults[C.rankings[0]?.id]?.node||'daily_metrics';
const nodePicker=()=>select('node',Object.fromEntries(Object.keys(D.catalog).map(t=>[t,t+(C.lineage[t]?' · changed':'')])),node,'Table');
function toast(msg){
  $('#notice').textContent=msg; $('#notice').classList.add('visible');clearTimeout(toast.t);
  toast.t=setTimeout(()=>$('#notice').classList.remove('visible'),2750)
}
function modal(title,body,wide=false){
  const el=$('#modal');
  el.className=wide?'wide':'';
  el.innerHTML=`<div class="between mh"><h2>${title}</h2><button class="ico" data-act="close" aria-label="Close dialog">${ic('close')}</button></div><div class="mb">${body}</div>`;
  if(!el.open)el.showModal();
}
function chart(key,series,reference,onset,labels,mode='main',third=null){
  const max=Math.max(...series,...reference,...(third||[]),.0001);
  const min=Math.min(0,...series,...reference,...(third||[]));
  const step0=(max-min)/4, mag=10**Math.floor(Math.log10(step0));
  const step=([1,1.5,2,2.5,3,4,5,6,8,10].find(v=>v*mag>=step0)||10)*mag;
  const top=Math.ceil(max/step)*step, bottom=Math.floor(min/step)*step;
  const h=200,w=1000, x=i=>i*w/(series.length-1), y=v=>h-(v-bottom)/(top-bottom)*h;
  const price=key==='revenue', axis=v=>key==='conversion'?pct(v,0):(price?'$':'')+(Math.abs(v)>=1000?+(v/1000).toFixed(1)+'k':+v.toFixed(1));
  const path=arr=>arr.map((v,i)=>i===0?`M0 ${y(v)}`:`C${x(i-.62)} ${y(arr[i-1])} ${x(i-.38)} ${y(v)} ${x(i)} ${y(v)}`).join(' ');
  const rows=Array.from({length:Math.round((top-bottom)/step)+1},(_,i)=>top-i*step);
  const active=onset!=null&&onset>=0;
  const ticks=series.length===24?[0,4,8,12,16,20,23]:series.length===12?[0,2,4,6,8,11]:[0,5,10,15,20,24,27];
  const mark=100*x(onset||0)/w;
  return `<div class="chart ${mode}"><div class="plot" role="img" tabindex="0" aria-label="${keys[key]} by time. Use the left and right keys to inspect each observation." data-chart="${esc(JSON.stringify({key,series,reference,labels,third}))}">
    ${rows.map(r=>`<div class="gridline" style="top:${y(r)/2}%"><span>${axis(r)}</span></div>`).join('')}
    ${ticks.map(i=>`<span class="xtick" style="left:${x(i)/10}%">${labels[i]}</span>`).join('')}
    <svg class="lines" viewBox="0 0 ${w} ${h}" preserveAspectRatio="none" aria-hidden="true">
    <defs><linearGradient id="${mode}fill" x1="0" y1="0" x2="0" y2="1"><stop stop-color="#865cff" stop-opacity=".24"/><stop offset="1" stop-color="#865cff" stop-opacity=".025"/></linearGradient></defs>
    <path d="${path(series)} L${w} ${h} H0 Z" fill="url(#${mode}fill)"/>
    <path d="${path(reference)}" fill="none" stroke="#96a1b5" stroke-width="2" stroke-dasharray="5 5" vector-effect="non-scaling-stroke"/>
    <path d="${path(series)}" stroke="#7140ee" fill="none" stroke-width="2.8" vector-effect="non-scaling-stroke"/>
    ${third?`<path d="${path(third)}" stroke="#009675" fill="none" stroke-width="2.4" vector-effect="non-scaling-stroke"/>`:''}</svg>
    ${active?`<div class="marker" style="left:${mark}%"><b style="top:${y(series[onset])/2}%"></b><span style="${mark<20?'transform:none':mark>80?'transform:translateX(-100%)':''}">${ic('bolt',13)} Shift · ${labels[onset]}</span></div>`:''}
    <div class="hair"></div><div role="status" class="tip"></div>
  </div></div>`
}
function chartHover(el,i){
  const {series,reference,key,labels,third}=JSON.parse(el.dataset.chart);
  i=Math.max(0,Math.min(series.length-1,i));el.dataset.point=i;
  const x=100*i/(series.length-1),tip=el.querySelector('.tip'),hair=el.querySelector('.hair');
  hair.style.cssText=`display:block;left:${x}%`;
  tip.style.cssText=`display:block;left:${x}%;transform:translateX(${x>55?'-106%':'6%'})`;
  tip.innerHTML=`<b>${esc(labels[i])}</b><br>Observed &nbsp; ${fmt(key,series[i],true)}<br>Expected &nbsp; ${fmt(key,reference[i],true)}${third?'<br>Replay &nbsp; '+fmt(key,third[i],true):''}`
}
document.addEventListener('pointermove',e=>{
 const el=e.target.closest('.plot');if(!el)return;
 const r=el.getBoundingClientRect();chartHover(el,Math.round((e.clientX-r.left)/r.width*(JSON.parse(el.dataset.chart).series.length-1)));
});
document.addEventListener('pointerout',e=>{
 const el=e.target.closest('.plot');if(el&&!el.contains(e.relatedTarget))el.querySelectorAll('.hair,.tip').forEach(n=>n.style.display='none');
});
document.addEventListener('keydown',e=>{
 if(e.target.matches('.plot')&&['ArrowLeft','ArrowRight'].includes(e.key)){
   e.preventDefault();chartHover(e.target,+(e.target.dataset.point||0)+(e.key==='ArrowLeft'?-1:1));
 }
});
