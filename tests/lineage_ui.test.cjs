// Run with node --test tests/lineage_ui.test.cjs, no DOM or npm dependency.
const { test } = require('node:test');
const assert = require('node:assert/strict');
const {layout, curve, trace, changes} = require('../dist/lineage.js');

function field(name, values=[], controls=[]) {
  return {name,depends:[...values,...controls], values, controls};
}
const catalog = {
  raw_purchases: {kind:'source', columns:[field('cents'),field('order_id')]},
  raw_sessions: {kind:'source', columns:[field('session_id')]},
  raw_ledger: {kind:'source', columns:[field('cents')]},
  fct_orders: {kind:'model', parents:['raw_purchases','raw_sessions'], columns:[
    field('cents',['raw_purchases.cents'],['raw_sessions.session_id']),
    field('order_id',['raw_purchases.order_id'],['raw_sessions.session_id'])
  ]},
  hourly_metrics: {kind:'metric', parents:['fct_orders'],columns:[
    field('revenue',['fct_orders.cents']),field('orders',[],['fct_orders.order_id'])
  ]},
  daily_metrics: {kind:'metric', parents:['hourly_metrics'],columns:[
    field('revenue',['hourly_metrics.revenue'])
  ]}
};

test('table paths exclude sibling join inputs and isolated controls', () => {
  const traced = trace(catalog,'raw_purchases');
  assert.deepEqual([...traced.nodes],['raw_purchases','fct_orders','hourly_metrics','daily_metrics']);
  assert.equal(traced.edges.size,3);
  assert.deepEqual([...trace(catalog,'raw_ledger').nodes],['raw_ledger']);
});
test('column trace distinguishes join conditions from selected measures', () => {
  const t = trace(catalog,'daily_metrics','revenue');
  assert.equal(t.edges.get('raw_sessions>fct_orders'),true);
  assert.equal(t.edges.get('raw_purchases>fct_orders'),false);
  assert.equal(t.fields.get('raw_purchases').has('order_id'),false);
  assert.equal(t.fields.get('hourly_metrics').has('orders'),false);
  assert.equal(t.fields.get('raw_sessions').has('session_id'),true);
  assert.ok(!t.nodes.has('raw_ledger'));
});
test('downstream field traversal preserves multiple paths and ignores siblings', () => {
  const t = trace(catalog,'raw_sessions','session_id');
  assert.deepEqual([...t.fields.get('hourly_metrics')].sort(),['orders','revenue']);
  assert.equal(t.edges.get('fct_orders>hourly_metrics'),false);
  assert.ok(!t.nodes.has('raw_purchases'));
});
test('quality changes are observable without consulting injection labels', () => {
  const q = {rows:1200,nulls:0,duplicates:0,lag:12};
  const snapshot = {quality:{a:{...q}},beforeQuality:{a:q}};
  assert.deepEqual(changes(snapshot,'a'),[]);
  snapshot.quality.a.duplicates = 2;
  snapshot.quality.a.lag = 150;
  snapshot.overrides = {a:'SELECT 1'};
  assert.deepEqual(changes(snapshot,'a'),['SQL changed','Duplicates changed from 0 to 2','Lag changed from 12 min to 150 min']);
});
test('all commerce graph connections fit the canvas, including injected join edges', () => {
  const nodes = {...catalog};
  for (const name of ['raw_users','raw_experiments','raw_impressions','raw_refunds']) nodes[name] = {kind:'source'};
  nodes.dim_sessions = {kind:'model',parents:['raw_sessions','raw_users','raw_experiments']};
  nodes.fct_refunds = {kind:'model',parents:['raw_refunds','fct_orders']};
  nodes.fct_orders = {kind:'model',parents:['raw_purchases','dim_sessions','raw_impressions']};
  nodes.hourly_metrics = {kind:'metric',parents:['dim_sessions','fct_orders','fct_refunds','raw_impressions']};
  const map = layout(nodes);
  assert.deepEqual(map.lanes.map(lane => lane.length),[7,3,2]);
  assert.equal(map.edges.length,13);
  for (const lane of map.lanes) {
    const ys = lane.map(name => map.positions[name].y);
    assert.ok(ys.every((y,i) => y + 62 <= map.height && (!i || y - ys[i-1] >= 62)));
  }
  for (const edge of map.edges) assert.doesNotMatch(curve(map,edge),/NaN|undefined/);
});
