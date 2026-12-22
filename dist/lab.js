/* Replay Room. Browser scenario engine, deterministic and independent of the SQL runner.
 * Sessions carry [id, user, day, hour, device, channel, variant, views, evenViewIds].
 * The view histogram is sufficient because the only joins on views use session_id.
 */
(function () {
  'use strict';
  const behavioral = new Set(['demand_drop', 'price_drop', 'ios_demand', 'promo_lift', 'refund_surge']);
  const noGap = r => r[3]<9 || r[3]>14;
  const byId = rows => new Map(rows.map(r=>[r[0],r]));
  const ids = (rows,k=0) => new Set(rows.map(r=>r[k]));
  const copy = r=>r.slice();
  const duplicate = rows=>rows.concat(rows.filter(r=>r[0]%2===0).map(copy));
  const fields = ['gross_cents','refund_cents','orders','sessions','impressions','refunds','settlements','paid','treatment','untracked','late','orphans','missingChannel','invalidAmount','duplicates'];
  const bucket = hour=>Object.fromEntries([['hour',hour], ...fields.map(k=>[k,0])]);
  function finish(m) {
    m.revenue=(m.gross_cents-m.refund_cents)/100;
    m.conversion=m.sessions ? m.orders/m.sessions : 0;
    return m;
  }
  // Preserve the user's injection order within each class. Customer changes
  // precede collection failures. Both query overrides run at join time.
  function simulate(day, codes=[]) {
    let sessions=day.sessions.map(copy), purchases=day.purchases.map(copy), refunds=day.refunds.map(copy);
    const source = byId(sessions);
    const ledger=byId(purchases.map(copy));
    const unique=new Set(codes);
    let dupViews=false, loseWeb=false, gap=false;
    const ordered=Array.from(unique).sort((a,b)=>Number(behavioral.has(b))-Number(behavioral.has(a)));
    for (const code of ordered) {
      switch(code) {
        case 'demand_drop':
        case 'ios_demand': {
          for(const [id,order] of ledger) {
            if(code==='demand_drop' ? id%2===0 : source.get(order[1])?.[4]==='iOS') ledger.delete(id);
          }
          purchases=purchases.filter(p=>ledger.has(p[0]));
          refunds=refunds.filter(r=>ledger.has(r[1]));
          break;
        }
        case 'price_drop':
          for(const rows of [ledger.values(),purchases,refunds]) for (const row of rows) row[4]=Math.trunc(row[4]/2);
          break;
        case 'promo_lift': {
          const sold=ids([...ledger.values()],1);
          for(const [sid,,date,hour] of sessions) if(sid%10===3 && !sold.has(sid)){
            const p=[1000000000+sid,sid,date,hour,4500+sid%9000,3];
            ledger.set(p[0],p.slice()); purchases.push(p);
          }
          break;
        }
        case 'refund_surge': {
          const returned=ids(refunds,1);
          for(const [id,,date,hour,cents] of ledger.values()) if(id%3===0 && !returned.has(id)) refunds.push([2000000000+id,id,date,hour,cents]);
          break;
        }
        case 'dup_sessions': sessions=duplicate(sessions); break;
        case 'dup_orders': purchases=duplicate(purchases); break;
        case 'dup_refunds': refunds=duplicate(refunds); break;
        case 'dup_impressions': dupViews=true; break;
        case 'impression_loss': loseWeb=true; break;
        case 'missing_partition': gap=true; sessions=sessions.filter(noGap); purchases=purchases.filter(noGap); break;
        case 'missing_orders': purchases=purchases.filter(noGap); break;
        case 'stale_feed': purchases=purchases.filter(p=>p[3]<18); break;
        case 'ios_tracking': purchases=purchases.filter(p=>source.get(p[1])?.[4]!=='iOS'); break;
        case 'android_tracking': purchases=purchases.filter(p=>source.get(p[1])?.[4]!=='Android'); break;
        case 'paid_tracking': purchases=purchases.filter(p=>source.get(p[1])?.[5]!=='Paid'); break;
        case 'delay': for(const p of purchases) if(p[3]>=13) p[5]=240; break;
        case 'null_amount': for(const p of purchases) if(p[0]%3===1) p[4]=null; break;
        case 'null_channel': for(const s of sessions) if(s[0]%3===2) s[5]=null; break;
        case 'schema_amount': for(const p of purchases) if(p[0]%2 && p[4]!==null) p[4]='USD '+p[4]; break;
        case 'currency_scale': for(const p of purchases) if(p[0]%3===0&&p[4]!==null) p[4]=(Number(p[4])||0)*100; break;
        case 'broken_key': for(const p of purchases) if(p[0]%2===1) p[1]=-p[1]; break;
        case 'refund_sign': for(const r of refunds) r[4]=-r[4]; break;
        case 'refund_loss': refunds=[]; break;
        case 'variant_skew': for(const s of sessions) s[6]='A'; break;
        case 'paid_mix': for(const s of sessions) if(s[5]==='Paid') s[5]='Organic'; break;
        case 'join_filter': case 'fanout': break;
        default: throw new Error('Unknown incident '+code);
      }
    }
    const hours=Array.from({length:24},(_,i)=>bucket(i)), totals=bucket(null);
    const visits=new Map(),views=new Map(),orders=new Map(),observedIds=new Set();
    // Count multiplicity in each dimension before expanding any fact rows.
    // This exactly reproduces repeated rows, without an intermediate cross product.
    for(const s of sessions){
      const h=hours[s[3]];
      h.sessions++; h.paid+=+(s[5]==='Paid'); h.treatment+=+(s[6]==='B'); h.missingChannel+=+(s[5]===null);
      visits.set(s[0],(visits.get(s[0])||0)+1);
    }
    for(const s of source.values()){
      if((gap&&!noGap(s)) || (loseWeb&&s[4]==='Web')) continue;
      const count=s[7]+(dupViews ? s[8]??Math.floor(s[7]/2) : 0);
      views.set(s[0], count); hours[s[3]].impressions+=count;
    }
    for(const [id,sid,,hour,cents,delay] of purchases){
      const h=hours[hour];
      if(observedIds.has(id)) h.duplicates++;
      observedIds.add(id);
      if(!visits.has(sid)) h.orphans++;
      if(delay>120) h.late++;
      if(typeof cents!=='number') h.invalidAmount++;
      if(delay>120 || !visits.has(sid) || (unique.has('join_filter')&&source.get(sid)[4]==='iOS')) continue;
      const n=visits.get(sid)*(unique.has('fanout') ? views.get(sid)||0 : 1);
      h.orders+=n; h.gross_cents+=(Number(cents)||0)*n;
      orders.set(id,(orders.get(id)||0)+n);
    }
    for(const [,id,,hour,cents] of refunds){
      const n=orders.get(id)||0;
      hours[hour].refunds+=n; hours[hour].refund_cents+=n*cents;
    }
    for(const [id,,,hour] of ledger.values()){
      hours[hour].settlements++;
      if(!observedIds.has(id)) hours[hour].untracked++;
    }
    for(const h of hours) for(const k of fields) totals[k]+=h[k];
    return {hours:hours.map(finish), totals:finish(totals),ordered};
  }
  if(typeof module!=='undefined' && module.exports) module.exports={simulate};
  if(typeof window==='undefined') return;
  const metrics={revenue:'Net revenue',orders:'Orders',conversion:'Conversion',sessions:'Sessions',refunds:'Refunds',impressions:'Impressions',
    settlements:'Settled orders',untracked:'Untracked orders',duplicates:'Repeat orders',orphans:'Orphan orders',late:'Late receipts',invalidAmount:'Invalid amounts',
    paid:'Paid sessions',treatment:'Variant B sessions',missingChannel:'Untagged sessions'};
  const escape = s=>String(s).replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
  const num=(k,n,full=false)=>k==='conversion' ? (n*100).toFixed(2)+'%' : n.toLocaleString('en-US',
    k==='revenue'? {style:'currency',currency:'USD',minimumFractionDigits:full?2:0,maximumFractionDigits:full?2:0}:{maximumFractionDigits:0});
  const compact=(k,n)=>k==='conversion' ? (n*100).toFixed(1)+'%' : (k==='revenue'?'$':'')+n.toLocaleString('en-US',{notation:'compact',maximumFractionDigits:1});
  const z=h=>String(h).padStart(2,'0')+':00';
  const example=[['Masked decline',['dup_orders','ios_tracking']],['Join explosion',['dup_sessions','fanout']],['Late or lost?',['delay','stale_feed','paid_tracking']]];
  const chartColors=['#8c94ac','#7546d6','#0c8d77'];
  const labels=['Clean','Incident','Preview'];
  function chart(key,graphs) {
    const series=graphs.map(g=>g.hours.map(h=>h[key]));
    const min=Math.min(0,...series.flat()), max=Math.max(key==='conversion'?0.01:4,...series.flat()), span=max-min;
    const x=i=>70+26*i, y=v=>18+148*(max-v)/span;
    const line=arr=>arr.map((v,i)=>(i?'L':'M')+x(i)+' '+y(v)).join(' ');
    return `<svg viewBox="0 0 700 205" role="img" aria-label="${metrics[key]} by UTC hour">
      ${Array.from({length:5},(_,i)=>max-i*span/4).map(v=>`<path d="M70 ${y(v)}H668" stroke="#eaebf3"/><text x="59" y="${y(v)+4}" text-anchor="end">${compact(key,v)}</text>`).join('')}
      ${[0,4,8,12,16,20,23].map(i=>`<text x="${x(i)}" y="191" text-anchor="middle">${z(i)}</text>`).join('')}
      ${series.map((arr,i)=>`<path fill="none" stroke-width="${i===1?2.8:2.2}" stroke="${chartColors[i]}" stroke-linejoin="round" stroke-linecap="round" stroke-dasharray="${i===1?'none':i===2?'6 5':'3 6'}" d="${line(arr)}"/>`).join('')}
      <line class="lab-pointer" stroke="#b5b8c8" y1="10" y2="166" x1="${x(12)}" x2="${x(12)}"/>
      ${series[0].map((v,i)=>`<rect data-hour="${i}" x="${x(i)-13}" y="1" width="26" height="176" fill="transparent"/>`).join('')}
    </svg>`;
  }
  function exportCSV(graphs) {
    const keys=Object.keys(metrics);
    const rows=[['scenario','active_faults','hour_utc',...keys]];
    graphs.forEach((g,i)=>g.hours.forEach(h=>rows.push([labels[i],g.ordered.join('|'),h.hour,...keys.map(k=>h[k])])));
    const url=URL.createObjectURL(new Blob([rows.map(r=>r.join(',')).join('\r\n')],{type:'text/csv;charset=utf-8'}));
    const link=document.createElement('a');
    link.href=url; link.download='replay-room-lab.csv'; link.click(); setTimeout(()=>URL.revokeObjectURL(url),1000);
  }
  window.drawLab=function drawLab(container,data) {
    const {lab, faults}=data;
    const clean=simulate(lab);
    let codes=new Set(example[0][1]), disabled=new Set(['dup_orders']), key='revenue', hour=12, graphs=[];
    const group=Object.create(null);
    for(const [id,fault] of Object.entries(faults)) (group[fault.kind]??=[]).push(id);
    const buttons=example.map(([name],i)=>`<button type="button" data-lab-preset="${i}">${name}</button>`).join('');
    container.innerHTML=`<div class="rrlab">
      <div class="lab-bar"><strong>Try a scenario</strong>${buttons}<button type="button" data-lab-action="reset">Reset</button>
        <button class="lab-csv" type="button" data-lab-action="csv"><svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.8" stroke-linecap="round"><path d="M12 3v12m-5-5 5 5 5-5M4 16v4h16v-4"/></svg> Export CSV</button>
      </div>
      <div class="lab-grid">
        <section class="lab-source">
          <div class="lab-pad"><div class="lab-heading"><h3>Inject failures</h3><span class="lab-count"></span></div>
            <input aria-label="Find a failure" type="search" placeholder="Filter failures or tables…" autocomplete="off">
          </div>
          <div class="lab-list">${Object.entries(group).map(([kind,ids])=>`<div class="lab-group">
            <h4>${escape(kind)}</h4>${ids.map(id=>`<label><input type="checkbox" data-inject="${id}"><span>${escape(faults[id].name)}</span></label>`).join('')}
          </div>`).join('')}<p hidden>No matching failures.</p></div>
          <p class="lab-foot">${num('',lab.sessions.length)} synthetic sessions · 24 hours UTC</p>
        </section>
        <div class="lab-results">
          <section>
            <div class="lab-pad lab-heading"><h3>Hourly impact</h3>
              <select aria-label="Chart metric">${Object.entries(metrics).map(([k,v])=>`<option value="${k}">${v}</option>`).join('')}</select>
            </div>
            <div class="lab-hero" aria-live="polite"></div>
            <div class="lab-plot"></div>
            <div class="lab-cursor">
              <input type="range" min="0" max="23" value="12" aria-label="Inspect hour">
              <div class="lab-read"></div>
            </div>
          </section>
          <section class="lab-pad">
            <div class="lab-heading"><h3>Repair preview</h3><button type="button" data-lab-action="all">Prevent all</button></div>
            <p class="lab-hint">Check a failure to rerun the day as if it never happened. Customer behavior changes are what-if estimates.</p>
            <div class="lab-fixes"></div>
          </section>
          <section>
            <div class="lab-pad lab-heading"><h3>Pipeline evidence</h3><span>Daily totals</span></div>
            <div class="lab-scroll"><table><thead><tr><th>Measure</th><th>Clean</th><th>Incident</th><th>Preview</th></tr></thead><tbody></tbody></table></div>
          </section>
        </div>
      </div>
      <p class="lab-note">The browser recomputes joins and daily metrics from a one-day snapshot. Behavior changes run first, followed by data failures in the order selected. Missing partitions span 09:00–14:59 UTC. Each preview starts from the original data.</p>
    </div>`;
    const root=container.querySelector('.rrlab'), one=s=>root.querySelector(s), all=s=>Array.from(root.querySelectorAll(s));
    const slider=one('input[type=range]');
    function inspect(t) {
      hour=+t; slider.value=hour;
      const values=graphs.map((g,i)=>labels[i]+' '+num(key,g.hours[hour][key],true));
      slider.setAttribute('aria-valuetext',z(hour)+' UTC, '+metrics[key]+', '+values.join(', '));
      const pointer=one('.lab-pointer');
      for(const attr of ['x1','x2']) pointer.setAttribute(attr,70+26*hour);
      one('.lab-read').innerHTML=`<b>${z(hour)}</b> `+graphs.map((g,i)=>`<span style="color:${chartColors[i]}">${labels[i]} <b>${num(key,g.hours[hour][key],true)}</b></span>`).join('');
    }
    function plot(){
      one('.lab-plot').innerHTML=chart(key,graphs);
      one('.lab-hero').innerHTML=graphs.map((g,i)=>{
        const v=g.totals[key], base=graphs[0].totals[key], delta=base===0?null:(v-base)/Math.abs(base);
        return `<div><span><i style="background:${chartColors[i]}"></i>${labels[i]}</span>
        <strong title="${num(key,v,true)}">${num(key,v)}</strong>
        <small>${!i?'Full day':delta===null?'Zero baseline':(delta>0?'+':'')+(delta*100).toFixed(1)+'% vs clean'}</small></div>`;
      }).join('');
      inspect(hour);
    }
    function update(refresh=true) {
      const active=[...codes], unmitigated=active.filter(k=>!disabled.has(k));
      graphs=[clean,active.length?simulate(lab,active):clean];
      if(disabled.size) graphs.push(unmitigated.length?simulate(lab,unmitigated):clean);
      one('.lab-count').textContent=codes.size+' selected';
      for(const input of all('[data-inject]')) input.checked=codes.has(input.dataset.inject);
      for(const button of all('[data-lab-preset]')) button.setAttribute('aria-pressed',String(example[+button.dataset.labPreset][1].join()===active.join()));
      const allButton=one('[data-lab-action=all]');
      allButton.disabled=!codes.size; allButton.textContent=codes.size && disabled.size===codes.size?'Undo all':'Prevent all';
      if(refresh) {
        one('.lab-fixes').innerHTML=graphs[1].ordered.map(id=>`<label><input type="checkbox" data-repair="${id}" aria-label="Prevent ${escape(faults[id].name)}">
          <span><strong>${escape(faults[id].name)}</strong><code>${escape(faults[id].node)}</code>
          <small>${escape(faults[id].fix)}</small></span></label>`).join('')||'<p>Choose a failure to test a repair.</p>';
      }
      for(const input of all('[data-repair]')) input.checked=disabled.has(input.dataset.repair);
      one('tbody').innerHTML=Object.entries(metrics).map(([k,title])=>`<tr><th scope="row">${title}</th>${graphs.map((g,i)=>`<td class="${i&&g.totals[k]!==clean.totals[k]?'lab-changed':''}">${num(k,g.totals[k],true)}</td>`).join('')}${disabled.size?'':'<td>—</td>'}</tr>`).join('');
      plot();
    }
    root.addEventListener('click',e=>{
      const b=e.target.closest('button');
      if(!b) return;
      if('labPreset' in b.dataset){codes=new Set(example[+b.dataset.labPreset][1]);disabled=new Set([example[+b.dataset.labPreset][1][0]]); update();}
      if(b.dataset.labAction==='reset'){codes.clear();disabled.clear();hour=12;key='revenue';one('select').value=key;one('[type=search]').value='';filter();update();}
      if(b.dataset.labAction==='csv') exportCSV(graphs);
      if(b.dataset.labAction==='all'){disabled=disabled.size===codes.size?new Set():new Set(codes);update(false);}
    });
    root.addEventListener('change',e=>{
      const el=e.target;
      if(el.tagName==='SELECT'){key=el.value;plot();return;}
      if(el.type!=='checkbox') return;
      const k=el.dataset.inject||el.dataset.repair;
      const target=el.dataset.inject?codes:disabled;
      if(el.checked) target.add(k); else {target.delete(k);disabled.delete(k);}
      update(!!el.dataset.inject);
    });
    function filter() {
      const term=one('[type=search]').value.toLowerCase().trim();
      for(const el of all('[data-inject]')){
        const fault=faults[el.dataset.inject];
        el.parentElement.hidden=![fault.name,fault.kind,fault.node,el.dataset.inject].join(' ').toLowerCase().includes(term);
      }
      for(const g of all('.lab-group')) g.hidden=!g.querySelector('label:not([hidden])');
      one('.lab-list p').hidden=!!one('.lab-group:not([hidden])');
    }
    one('[type=search]').addEventListener('input',filter);
    slider.addEventListener('input',()=>inspect(slider.value));
    one('.lab-plot').addEventListener('pointermove',e=>{if(e.target.dataset.hour!==undefined) inspect(e.target.dataset.hour);});
    one('.lab-plot').addEventListener('pointerdown',e=>{if(e.target.dataset.hour!==undefined) inspect(e.target.dataset.hour);});
    update();
  };
})();
