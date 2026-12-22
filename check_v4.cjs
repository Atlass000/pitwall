const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const elems={},document={getElementById(id){return elems[id]??={style:{},parentElement:{style:{}}}},addEventListener(){}};
const c=vm.createContext({document,setInterval,clearInterval});
const run=q=>vm.runInContext(q,c);
for(const m of fs.readFileSync('Dashboard.html','utf8').matchAll(/<script src="([^"]+)"/g))run(fs.readFileSync(m[1],'utf8'));
const qs=run("qScores(20,14,'S',false,false,1)");
[-1.617401191574391,-1.7465441252351217,-1.568841728167147,-1.7396255802102483,-2.633482196743639].forEach((v,i)=>assert(Math.abs(v-qs[i])<1e-8));
for(const policy of ['DDQN','Rule','Custom'])for(const weather of ['Rain','Dry','Shower'])for(const seed of [1,7,9]){
 const path=run("runTwin({...v4,weather:'"+weather+"',seed:"+seed+"},2,'"+policy+"')");
 assert.equal(path.length,44);
 for(const f of path){
    assert.equal(new Set(f.rows.map(r=>r.rank)).size,20);
    for(const car of f.rows){
        assert(car.battery>=.48-1e-9&&car.battery<=3.68+1e-9&&car.fuel>0);
        if(car.out)continue;
        assert(Math.abs(car.startE+car.stored-car.draw-car.battery)<1e-8);
        assert(Math.abs(car.sectors.reduce((a,b)=>a+b,0)-car.last)<1e-8);
        assert(car.last>0&&car.gap>=0&&car.queue>=0)
    }
 }
}
const branch=run("runTwin(v4,0,'Rule',F[31])");
assert.equal(branch.length,12);
assert.equal(JSON.stringify(branch),JSON.stringify(run("runTwin(v4,0,'Rule',F[31])")));
run("tab=20;render()");
assert(elems.view.innerHTML.includes('unverified'));
assert(['2025','2026','START-VALIDATION.cmd'].every(t=>elems.view.innerHTML.includes(t)));
const plan=fs.readFileSync('examples/chronological.csv','utf8').trim().split(/\r?\n/).slice(1).map(s=>s.split(','));
const allRounds=run('historicalScreen()');
for(const year of ['2022','2023','2024']){
 const rounds=plan.filter(r=>r[0]===year).map(r=>r[1]);
 assert(allRounds.includes('<b>'+year+'</b> &nbsp; '+rounds.join(', ')+'</p>'))
}
assert.throws(()=>run("checkReport({source:'fixture'})"));
assert.throws(()=>run("checkAnchors({source:'fixture'})"));
run("realFrames=checkAnchors({schema:'pitwall-anchors-1',source:'FastF1',title:'test only',frames:[{lap:20,finish:55,omitted:[],rain:false,rows:Array.from({length:7},(_,j)=>({code:'T'+j,team:'Car'+Math.floor(j/2),rank:j+1,tyre:'S',age:10,pace:.2,stops:1,gap:j*2}))}]});render()");
assert(elems.view.innerHTML.includes('simulated finish')&&!/NaN|undefined|Infinity/.test(elems.view.innerHTML));
console.log('DDQN parity, 27 full races, charge/sector/order invariants, replay fork and offline import checks passed.');
