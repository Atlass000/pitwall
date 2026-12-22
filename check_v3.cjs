// Deterministic contract tests. No native browser or network required.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const elems={},handlers={};
const document={getElementById(id){return elems[id]??={style:{},parentElement:{style:{}}}},addEventListener(name,f){(handlers[name]??=[]).push(f)}};
const c=vm.createContext({document,setInterval,clearInterval});
const run=q=>vm.runInContext(q,c);
for(const m of fs.readFileSync('Dashboard.html','utf8').matchAll(/<script src="([^"]+)"/g))run(fs.readFileSync(m[1],'utf8'));
assert.equal(run('modes.length'),21);
for(const lap of [1,15,30,43,44]){
 run('jump('+lap+')');
 const pred=run('finishForecast(F[lap-1],500)');
 for(const [key,total] of [['win',1],['top',3],['points',10],['position',210]])assert(Math.abs(pred.reduce((s,x)=>s+x[key],0)-total)<1e-5);
 const ctx=run('riskContext(F[lap-1])');
 assert.equal(ctx.pairs.length,190);
 assert.equal(new Set(ctx.pairs.map(v=>v.i+','+v.j)).size,190);
 assert(ctx.pairs.every(p=>p.chance>=0&&p.chance<=1));
 if(lap===44)assert(ctx.drivers.every(v=>v.dnf===0));
}
assert.deepEqual(Array.from(run('queueBox([0,1,7],[2.5,3,1])')),[0,1.5,0]);
assert.deepEqual(Array.from(run('queueBox([1,0],[2,3])')),[2,0]);
run('lab.rain=100;lab.stack=1;lab.congestion=0');
const plan=run('stopPlans(F[5],0,1,60)');
assert.equal(plan.strategies.length,25);
assert(plan.strategies.every(v=>v.traffic===0));
assert.equal(plan.rain,1);
assert(plan.strategies.every((r,k)=>!k||plan.strategies[k-1].time<=r.time));
const sample=JSON.parse(fs.readFileSync('examples/standings.json','utf8'));
c.sample=sample;
run('applyFeed(sample);tab=14;render()');
assert(elems.view.innerHTML.includes('Fictional mini league'));
const odds=run('titleScenarios(feed.entries,3,1,4,400)');
assert.equal(odds.moved[0],3);
assert.equal(odds.after.reduce((a,b)=>a+b),odds.base.reduce((a,b)=>a+b));
for(const v of [odds.scenario.car,odds.scenario.team,odds.baseline.car,odds.baseline.team])assert(Math.abs(v.reduce((a,b)=>a+b)-1)<1e-8);
assert.throws(()=>run("checkedFeed({...sample,entries:[sample.entries[0],sample.entries[0]]})"));
run("applyFeed({...sample,label:'<svg onload=bad>'});render()");
assert(!elems.view.innerHTML.includes('<svg onload'));
for(const [q,k] of [['Why did the forecast change?','reason'],['Can we pass the rival?','duel'],['Mechanical failure?','failure'],['Title chances?','title'],['Safety car risk?','alert'],['When should we pit?','pit'],['Compare teammate pace','teammate'],['Who can win?','winner'],['unrelated data','unknown']]){
 assert.equal(run('intent('+JSON.stringify(q)+')'),k);
 assert(run('engineerAnswer('+JSON.stringify(q)+')').length>14)
}
for(const mode of ['Vehicle','Track'])for(const tilt of [15,46,85])for(const angle of [-90,22,135]){
 run('tab=15;lab.mode="'+mode+'";lab.angle='+angle+';lab.tilt='+tilt+';render()');
 const html=elems.view.innerHTML;
 assert(html.includes('<polygon')&&html.includes('3.41')&&html.includes('2.93')&&!/NaN|Infinity|undefined/.test(html));
}
run('validateFP({...FINGERPRINT_DATA,simulated:false})');
assert.throws(()=>run('validateFP({...FINGERPRINT_DATA,simulated:false,embedding:[]})'));
console.log('Passed V3 contracts, pair ordering, podium mass, box queues, risk horizon, title points, local imports, engineer routing and 18 projections.');
