const {test}=require('node:test');
const assert=require('node:assert/strict');
const fs=require('node:fs');
const vm=require('node:vm');
function read(name){return fs.readFileSync('dist/'+name,'utf8')}
function fixture(){
  const elements={};
  const document={
    addEventListener(){},
    querySelector(sel){return elements[sel]??=( {innerHTML:'',close(){},showModal(){},classList:{remove(){}},focus(){}} )},
    body:{classList:{remove(){}}}
  };
  const ctx=vm.createContext({document,console,location:{hash:''},window:{addEventListener(){},scrollTo(){}},
    fetch:()=>new Promise(()=>{}),read, setTimeout,clearTimeout});
  for(const f of ['ui','views','app'])vm.runInContext(read(f+'.js'),ctx,{filename:f+'.js'});
  vm.runInContext("D=JSON.parse(read('data.json'));D.bench=JSON.parse(read('summary.json'));C=JSON.parse(read('cases/INC-1042.json'));draw()",ctx);
  return {ctx, elements}
}
test('initial investigation and all fixed routes render from checked-in data',()=>{
  const {ctx,elements}=fixture();
  assert.match(elements['#main'].innerHTML,/82,709/);
  for(const name of ['quality','sql','records','report','inbox','challenge','bench']){
    vm.runInContext("page='"+name+"';draw()",ctx);
    assert.ok(elements['#main'].innerHTML.length>300);
    assert.doesNotMatch(elements['#main'].innerHTML,/undefined|NaN|Infinity/);
  }
});
test('all incident views, alternative interventions, SQL versions and challenge hiding',()=>{
  const {ctx,elements}=fixture();
  for(const c of JSON.parse(read('data.json')).cases){
    const markup=vm.runInContext("C=JSON.parse(read('cases/"+c.id+".json'));metric=C.metric;challenge=false;node=lead();[overview(),postmortem(),sqlView(),recordView(),quality()].join('')",ctx);
    assert.doesNotMatch(markup,/undefined|NaN|Infinity/);
    vm.runInContext("for(const id of Object.keys(C.previews)){ preview(id) }; challenge=true;page='overview';draw()",ctx);
    assert.doesNotMatch(elements['#main'].innerHTML,/Root cause analysis|Postmortem|Replay pipeline/);
    assert.match(elements['#modal'].innerHTML,/Clean simulation/);
  }
});
test('historical medians and replay profiles are coherent with the sampled day',()=>{
 const d=JSON.parse(read('data.json'));
 assert.equal(d.history.length,27);
 for(const s of d.cases){
   const c=JSON.parse(read('cases/'+s.id+'.json'));
   assert.equal(c.alertCount,c.alerts.length);
   for(const pack of [c,...Object.values(c.previews)]){
     assert.equal(pack.hourly.length,24);
     for(const k of ['orders','sessions','refunds','revenue','impressions']){
       assert.ok(Math.abs(pack.hourly.reduce((a,h)=>a+h[k],0)-pack.profile[k])<1e-6);
     }
   }
 }
});
