/* Replay Room · dependency explorer. No framework, network or third-party graph runtime. */
(() => {
  'use strict';
  const escape = value => String(value ?? '').replace(/[&<>"']/g, c => ({
    '&':'&amp;', '<':'&lt;', '>':'&gt;', '"':'&quot;', "'":'&#39;'
  })[c]);
  const number = n => n == null ? '—' : Number(n).toLocaleString('en-US');
  const icons = {
    graph:'<rect x="3" y="3" width="7" height="6" rx="1.5"/><rect x="14" y="15" width="7" height="6" rx="1.5"/><rect x="3" y="15" width="7" height="6" rx="1.5"/><path d="M6.5 9v6m0-3h11v3"/>',
    source:'<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14a8 3 0 0 0 16 0V5M4 12a8 3 0 0 0 16 0"/>',
    model:'<path d="m12 3 10 5-10 5L2 8Zm-10 9 10 5 10-5M2 16l10 5 10-5"/>',
    metric:'<path d="M4 4v16h16M9 15v-4m5 4V6m5 9V9"/>',
    issue:'<path d="M10.2 4a2 2 0 0 1 3.6 0l8 14a2 2 0 0 1-1.8 3H4a2 2 0 0 1-1.8-3ZM12 10v4m0 3v.1"/>',
    plus:'<path d="M5 12h14M12 5v14"/>',
    minus:'<path d="M5 12h14"/>',
    close:'<path d="m6 6 12 12M6 18 18 6"/>',
    fit:'<path d="M4 9V4h5m6 0h5v5m0 6v5h-5m-6 0H4v-5"/>',
    search:'<circle cx="10" cy="10" r="6.5"/><path d="m15 15 5.5 5.5"/>',
    table:'<rect x="3" y="4" width="18" height="16" rx="2"/><path d="M3 10h18M3 15h18M10 10v10"/>',
    sql:'<path d="m7 7-5 5 5 5m10-10 5 5-5 5m-3-13-4 16"/>',
    chevron:'<path d="m8 10 4 4 4-4"/>',
    branch:'<path d="M6 5v12m2-5h4a6 6 0 0 0 6-6"/><circle cx="6" cy="19" r="2"/><circle cx="18" cy="4" r="2"/>'
  };
  const icon = (key, size = 16) => `<svg width="${size}" height="${size}" viewBox="0 0 24 24" fill="none" stroke="currentColor" stroke-width="1.85" stroke-linecap="round" stroke-linejoin="round" aria-hidden="true">${icons[key] || icons.model}</svg>`;
  const groups = ['source', 'model', 'metric'];
  const titles = ['Sources', 'Models', 'Metrics'];
  const cellWidth = 180, cellHeight = 62, inset = 22, xStep = 258, yStep = 80;
  const mapWidth = inset * 2 + 2 * xStep + cellWidth;
  const left = group => inset + group * xStep;
  const tableOf = ref => ref.split('.')[0];
  const fieldOf = ref => ref.split('.').slice(1).join('.');
  let serial = 0;

  // Keep the same coordinates across incidents. Sorting by upstream role reduces
  // crossings for the commerce DAG, even when an override adds an extra join.
  function layout(catalog) {
    const order = ['raw_impressions','raw_users','raw_sessions','raw_experiments',
      'raw_purchases','raw_refunds','raw_ledger','dim_sessions','fct_orders',
      'fct_refunds','hourly_metrics','daily_metrics'];
    const priority = key => order.includes(key) ? order.indexOf(key) : order.length;
    const names = Object.keys(catalog).sort((a,b) => priority(a) - priority(b));
    const lanes = groups.map(kind => names.filter(n => (catalog[n].kind || 'model') === kind));
    const height = 64 + yStep * Math.max(5, ...lanes.map(lane => lane.length));
    const positions = {};
    lanes.forEach((lane, col) => lane.forEach((n, row) => {
      const preferred = {dim_sessions:216, fct_orders:376, fct_refunds:472,
        hourly_metrics:248, daily_metrics:400};
      const fixed = lanes[0].length === 7 && lane.every(k => k in preferred);
      const y = !col ? 56 + yStep * row : fixed ? preferred[n] :
        56 + ((height - 56) / (lane.length + 1)) * (row+1) - cellHeight/2;
      positions[n] = {x:left(col), y, col};
    }));
    const edges = [];
    for (const [name, node] of Object.entries(catalog)) {
      for (const parent of node.parents || []) {
        if (positions[parent] && positions[name]) edges.push([parent, name]);
      }
    }
    return {lanes, height, positions, edges};
  }

  function curve({positions}, [from,to]) {
    const p = positions[from], q = positions[to];
    if (p.col === q.col) {
      const x = p.x + cellWidth/2;
      return `M${x} ${p.y+cellHeight} V${q.y-4}`;
    }
    if (p.col === 0 && q.col === 2) {
      const x = q.x + cellWidth/2, y = p.y + cellHeight/2;
      return `M${p.x+cellWidth} ${y} H${x-40} Q${x} ${y} ${x} ${y+40} V${q.y-4}`;
    }
    const x = p.x+cellWidth, y = p.y + cellHeight/2;
    const dx = q.x - 4, dy = q.y + cellHeight/2 + Math.sign(y-q.y-cellHeight/2)*16;
    const bend = (dx-x)*0.55;
    return `M${x} ${y} C${x+bend} ${y},${dx-bend} ${dy},${dx} ${dy}`;
  }

  // Walk upstream and downstream independently. An undirected walk would
  // incorrectly highlight unrelated sibling inputs at every join.
  function trace(catalog, selected, column) {
    const incoming = new Map(), outgoing = new Map();
    const fields = new Map(), nodes = new Set(), edges = new Map();
    function link(from, to, control = false) {
      const edge = {from, to, control};
      if (!incoming.has(to)) incoming.set(to, []);
      if (!outgoing.has(from)) outgoing.set(from, []);
      incoming.get(to).push(edge);
      outgoing.get(from).push(edge);
    }
    for (const [name,node] of Object.entries(catalog)) {
      if (!column) {
        for (const parent of node.parents || []) link(parent, name);
      } else {
        for (const field of node.columns || []) {
          for (const ref of field.depends || []) {
            link(ref, name+'.'+field.name, field.controls?.includes(ref) && !field.values?.includes(ref));
          }
        }
      }
    }
    function walk(adjacency, key) {
      const seen = new Set(), todo = [column ? selected+'.'+column : selected];
      while (todo.length) {
        const ref = todo.pop();
        if (seen.has(ref)) continue;
        seen.add(ref);
        const table = tableOf(ref);
        nodes.add(table);
        if (column) {
          if (!fields.has(table)) fields.set(table,new Set());
          fields.get(table).add(fieldOf(ref));
        }
        for (const edge of adjacency.get(ref) || []) {
          const id = tableOf(edge.from)+'>'+tableOf(edge.to);
          // Mixed value and predicate paths display as solid value edges.
          edges.set(id, (edges.get(id) ?? true) && !!edge.control);
          todo.push(edge[key]);
        }
      }
    }
    walk(incoming, 'from');
    walk(outgoing, 'to');
    return {fields,nodes,edges};
  }

  const stats = [
    ['rows','Rows'], ['nulls','Missing values'], ['duplicates','Duplicates'], ['lag','Lag']
  ];
  const value = (key, n) => n == null ? '—' : key === 'lag' ? number(n)+' min' : number(n);
  function changes(data, name) {
    const q = data.quality?.[name] || {}, old = data.beforeQuality?.[name] || {};
    const notes = [];
    if (data.overrides?.[name]) notes.push('SQL changed');
    if (data.lineage?.[name]?.columns?.some(c => c.expected && c.type !== c.expected)) notes.push('Storage type changed');
    for (const [key, title] of stats) {
      if (q[key] == null || old[key] == null || q[key] === old[key]) continue;
      notes.push(`${title} changed from ${value(key,old[key])} to ${value(key,q[key])}`);
    }
    return notes;
  }

  function drawLineage(container, data, baseCatalog, onNavigate) {
    const catalog = {...baseCatalog, ...data.lineage};
    const map = layout(catalog);
    const names = map.lanes.flat();
    if (!names.length) {
      container.textContent = 'This snapshot has no lineage metadata.';
      return;
    }
    const id = 'rrl-'+(++serial);
    const notes = Object.fromEntries(names.map(name => [name, changes(data,name)]));
    let selected = names.includes(data.focus) ? data.focus :
      names.find(n => notes[n].length) || names.at(-1);
    let column = '', tab = 'Schema', scale = 1, auto = true;
    const button = (action,label,children,attrs='') =>
      `<button type="button" data-rrl="${escape(action)}" aria-label="${escape(label)}" title="${escape(label)}" ${attrs}>${children}</button>`;
    container.innerHTML = `<div class="rrl">
      <section class="rrl-map" aria-label="Data lineage map">
        <div class="rrl-bar">
          <strong>${icon('graph',18)} Pipeline map</strong>
          <label class="rrl-pick">${icon('search')}
            <select aria-label="Find a table">${map.lanes.map((lane,i) => `<optgroup label="${titles[i]}">${lane.map(n =>
              `<option value="${escape(n)}">${escape(n)}</option>`).join('')}</optgroup>`).join('')}</select>${icon('chevron')}
          </label>
        </div>
        <div class="rrl-scroll" tabindex="0" role="group" aria-label="Pipeline graph. Scroll to pan. Use plus and minus to zoom or zero to fit.">
          <div class="rrl-frame"><div class="rrl-stage" style="width:${mapWidth}px;height:${map.height}px"></div></div>
        </div>
        <div class="rrl-foot">
          <div class="rrl-key" aria-live="polite"></div>
          <div class="rrl-tools">
            ${button('out','Zoom out',icon('minus'))}
            ${button('reset','Reset zoom','100%')}
            ${button('in','Zoom in',icon('plus'))}
            ${button('fit','Fit pipeline to view',icon('fit'))}
          </div>
        </div>
      </section>
      <section class="rrl-inspector" aria-label="Table details"></section>
    </div>`;
    const root = container.querySelector('.rrl');
    const $ = selector => root.querySelector(selector);
    const scroller = $('.rrl-scroll'), stage = $('.rrl-stage'), frame = $('.rrl-frame');
    const inspector = $('.rrl-inspector'), select = $('.rrl-pick select');
    const minZoom = () => Math.min(0.55, fitZoom());
    const fitZoom = () => Math.max(0.25, Math.min(scroller.clientWidth/mapWidth, scroller.clientHeight/map.height));
    function center() {
      const p = map.positions[selected];
      scroller.scrollLeft = (p.x+cellWidth/2)*scale - scroller.clientWidth/2;
      scroller.scrollTop = (p.y+cellHeight/2)*scale - scroller.clientHeight/2;
    }
    function zoom(next) {
      scale = Math.min(1.8, Math.max(minZoom(),next));
      frame.style.width = mapWidth * scale + 'px';
      frame.style.height = map.height * scale + 'px';
      stage.style.transform = `scale(${scale})`;
      $('[data-rrl="reset"]').textContent = Math.round(scale*100)+'%';
      $('[data-rrl="out"]').disabled = scale <= minZoom()+0.001;
      $('[data-rrl="in"]').disabled = scale >= 1.799;
      center();
    }

    function graph() {
      const traced = trace(catalog,selected,column);
      select.value = selected;
      const edges = map.edges.map(pair => {
        const key = pair.join('>');
        const active = traced.edges.has(key);
        const type = active ? 'active' : 'gray';
        return `<path d="${curve(map,pair)}" fill="none" stroke="${active ? '#805dea' : '#c3c8d5'}"
          stroke-width="${active ? 2.2 : 1.65}" ${traced.edges.get(key) ? 'stroke-dasharray="5 5"' : ''}
          marker-end="url(#${id}-${type})"/>`;
      }).join('');
      stage.innerHTML = `<svg class="rrl-wires" width="${mapWidth}" height="${map.height}" aria-hidden="true">
        <defs>${['gray','active'].map((t,i) => `<marker id="${id}-${t}" viewBox="0 0 8 8" refX="7" refY="4" markerWidth="8" markerHeight="8" markerUnits="userSpaceOnUse" orient="auto"><path fill="${i ? '#805dea' : '#c3c8d5'}" d="M0 0 8 4 0 8Z"/></marker>`).join('')}</defs>${edges}</svg>`
        + map.lanes.map((lane,i) => `<div class="rrl-lane" style="left:${left(i)}px">${titles[i]} <span>${lane.length}</span></div>`).join('')
        + names.map(name => {
          const p = map.positions[name], node = catalog[name];
          const fields = [...(traced.fields.get(name) || [])];
          const subtext = fields.length ? fields[0]+(fields.length>1 ? ' +'+(fields.length-1) : '') :
            number(data.quality?.[name]?.rows)+(data.quality?.[name]?.rows===1 ? ' row' : ' rows');
          const label = [name,fields.join(', '),...notes[name]].filter(Boolean).join(' · ');
          const style = `left:${p.x}px;top:${p.y}px;width:${cellWidth}px;height:${cellHeight}px`;
          return button('node', label, `<span class="rrl-badge rrl-${groups[p.col]}">${icon(node.kind,17)}</span>
            <span class="rrl-titles"><b>${escape(node.label||name)}</b><small>${escape(subtext)}</small></span>
            ${notes[name].length ? `<span class="rrl-warn">${icon('issue',14)}</span>` : ''}`,
          `class="rrl-node ${traced.nodes.has(name) ? 'rrl-connected' : ''}" data-name="${escape(name)}" aria-pressed="${name===selected}" style="${style}"`);
        }).join('');
      $('.rrl-key').innerHTML = column ?
        `<code title="${escape(selected+'.'+column)}">${escape(column)}</code>
         <span>${traced.nodes.size} tables</span>${button('clear','Clear column trace',icon('close'))}` :
        `<span class="rrl-keyline">Connected</span>
         <span title="Row count, missing values, duplicates, lag or SQL changed from the reference run">${icon('issue',15)} Changed</span>`;
    }

    function link(name, field) {
      if (!Object.hasOwn(catalog,name)) return '';
      const full = field ? name+'.'+field : name;
      return button('link',full, `${icon(field?'branch':'table',14)}<code>${escape(full)}</code>`,
        `class="rrl-link" data-name="${escape(name)}" data-field="${escape(field)}"`);
    }
    function schema(node) {
      const fields = node.columns || [];
      return `<p class="rrl-note">Select a column to trace its inputs and downstream uses.</p>
        ${fields.map(field => {
          const active = field.name === column;
          const refs = field.depends || [];
          const description = active ? `<div class="rrl-explain">
            <p>${escape(field.description)}</p>
            ${refs.length ? ['Values','Joins, filters and grouping'].map((label,i) => {
              const sources = i ? (field.controls || []) : (field.values || refs);
              return sources.length ? `<strong>${label}</strong>${sources.map(r => link(tableOf(r),fieldOf(r))).join('')}` : '';
            }).join('') : '<strong>No upstream columns</strong>'}
            <p>Dashed paths indicate a dependency through a predicate or grouping only.</p>
          </div>` : '';
          return button('field',field.name+' · '+field.type,
            `${icon('branch',15)}<code>${escape(field.name)}</code><small>${escape(field.type)}</small>`,
            `class="rrl-field" data-field="${escape(field.name)}" aria-pressed="${active}"`) + description;
        }).join('')}`;
    }
    function dependencies(node) {
      const kids = names.filter(name => catalog[name].parents?.includes(selected));
      const related = (title, refs) => `<div class="rrl-related"><strong>${title} · ${refs.length}</strong>
        ${refs.length ? refs.map(key => link(key)).join('') : '<p>None in this pipeline</p>'}</div>`;
      return related('Inputs',node.parents||[]) + related('Consumers',kids);
    }
    function versions(node) {
      const current = data.overrides?.[selected] || node.sql;
      const versions = [...(node.versions||[])];
      if (current && !versions.some(v => v.sql === current)) {
        versions.unshift({id:'Snapshot',summary:'SQL used in this run',sql:current});
      }
      return versions.map(v => `<details class="rrl-version">
        <summary>${escape(v.id)}${v.sql === current && (v.id === node.version || v.id === 'Snapshot') ? ' · Active' : ''}</summary>
        <p>${escape(v.summary)}</p>
        ${v.schema ? `<pre>${Object.entries(v.schema).map(([name,type]) => escape(name+' '+type)).join('\n')}</pre>` : ''}
        ${v.sql ? `<pre>${escape(v.sql)}</pre>` : ''}</details>`
      ).join('') || '<p>No versions recorded</p>';
    }
    function details() {
      const node = catalog[selected], q = data.quality?.[selected] || {}, old = data.beforeQuality?.[selected] || {};
      const views = {Schema:schema, Dependencies:dependencies, Versions:versions};
      const actions = typeof onNavigate === 'function' ? `<div class="rrl-actions">
        ${button('sql','Compare SQL for '+selected,icon('sql')+'Compare SQL')}
        ${button('records','Inspect records for '+selected,icon('table')+'Records')}
      </div>` : '';
      inspector.innerHTML = `<div class="rrl-intro">
        <div class="rrl-heading"><span class="rrl-badge rrl-${groups[map.positions[selected].col]}">${icon(node.kind,19)}</span>
        <div aria-live="polite"><strong>${escape(node.label || selected)}</strong><code>${escape(selected)}</code></div>
        <small title="${escape(node.version)}">${escape(node.version?.slice(0,8))}</small></div>
        <p>${escape(node.description)}</p>${actions}
        <table aria-label="Data quality metrics"><thead><tr><th>Profile</th><th>Reference</th><th>Observed</th></tr></thead><tbody>
        ${stats.map(([k,title]) => `<tr><th scope="row">${title}</th><td>${value(k,old[k])}</td>
          <td class="${old[k]!=null && old[k]!==q[k] ? 'rrl-diff' : ''}">${value(k,q[k])}</td></tr>`).join('')}
        </tbody></table>
        ${data.overrides?.[selected] ? '<div class="rrl-change">'+icon('issue',14)+' Transformation SQL changed</div>' : ''}
        ${notes[selected].includes('Storage type changed') ? '<div class="rrl-change">'+icon('issue',14)+' Column storage type changed</div>' : ''}
        </div>
        <div class="rrl-tabs" role="group" aria-label="Table metadata">${Object.keys(views).map(k =>
          button('tab',k,k,`data-tab="${k}" aria-pressed="${k===tab}"`)).join('')}</div>
        <div class="rrl-detail">${views[tab](node)}</div>`;
      const row = $('.rrl-field[aria-pressed="true"]');
      if (row) $('.rrl-detail').scrollTop = row.offsetTop-4;
    }
    function choose(name, field='', nextTab='Schema') {
      if (!Object.hasOwn(catalog,name)) return;
      selected = name;
      column = field;
      tab = nextTab;
      graph();
      details();
      center();
    }
    select.addEventListener('change',() => choose(select.value));
    const focus = selector => $(selector)?.focus({preventScroll:true});
    function adjust(action) {
      auto = action === 'fit';
      zoom(auto ? fitZoom() : action==='reset' ? 1 : scale*(action==='in' ? 1.2 : 1/1.2));
    }
    root.addEventListener('click',event => {
      const el = event.target.closest('button[data-rrl]');
      if (!el || el.disabled) return;
      const {rrl:action, name, field} = el.dataset;
      switch (action) {
        case 'in': case 'out': case 'fit': case 'reset': adjust(action); break;
        case 'node':
          choose(name);
          focus('.rrl-node[aria-pressed="true"]');
          break;
        case 'link':
          choose(name,field,field ? 'Schema' : 'Dependencies');
          focus(field ? '.rrl-field[aria-pressed="true"]' : '.rrl-tabs button[aria-pressed="true"]');
          break;
        case 'field':
          choose(selected,column===field ? '' : field);
          [...root.querySelectorAll('.rrl-field')].find(b => b.dataset.field===field)?.focus();
          break;
        case 'tab':
          tab = el.dataset.tab;
          details();
          focus('.rrl-tabs button[aria-pressed="true"]');
          break;
        case 'clear': choose(selected); focus('.rrl-node[aria-pressed="true"]'); break;
        case 'sql': case 'records': onNavigate?.(action,selected); break;
      }
    });
    scroller.addEventListener('keydown',event => {
      if (event.ctrlKey || event.metaKey || event.altKey) return;
      const cmd = {'+':'in','=':'in','-':'out','0':'fit'}[event.key];
      if (cmd) {event.preventDefault(); adjust(cmd);}
    });
    let grab;
    scroller.addEventListener('pointerdown',event => {
      if (event.pointerType!=='mouse' || event.button!==0 || event.target.closest('button')) return;
      scroller.setPointerCapture(event.pointerId);
      grab = [event.clientX+scroller.scrollLeft,event.clientY+scroller.scrollTop];
      scroller.classList.add('rrl-grab');
    });
    scroller.addEventListener('pointermove',event => {
      if (!grab) return;
      scroller.scrollLeft = grab[0]-event.clientX;
      scroller.scrollTop = grab[1]-event.clientY;
    });
    scroller.addEventListener('lostpointercapture',() => {
      grab = null;
      scroller.classList.remove('rrl-grab');
    });
    graph();
    details();
    function resize() {
      if (auto) zoom(Math.max(0.82,fitZoom()));
    }
    resize();
    if (typeof ResizeObserver !== 'undefined') {
      const observer = new ResizeObserver(() => {
        if (!root.isConnected) observer.disconnect();
        else resize();
      });
      observer.observe(scroller);
    }
  }

  if (typeof window !== 'undefined') window.drawLineage = drawLineage;
  if (typeof module !== 'undefined' && module.exports) module.exports = {layout,curve,trace,changes,drawLineage};
})();
