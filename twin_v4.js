'use strict';
// Full-distance reduced-order twin. No remote data, no future frames during a replay fork.
const v4={policy:'Rule',weather:'Shower',caution:'Lap 15',wear:100,energy:70,boost:0,seed:7,anchor:'Grid',manual:18,compound:'H',retire:'On',setup:'Balanced'};
function pick4(k,title,values){
 return '<label>'+title+' <select data-vfour="'+k+'">'+values.map(v=>'<option value="'+v+'" '+(v4[k]===v?'selected':'')+'>'+v+'</option>').join('')+'</select></label>'
}
document.addEventListener('change',e=>{
 const k=e.target.dataset?.vfour;
 if(k&&Object.hasOwn(v4,k)){v4[k]=typeof v4[k]==='number'?Number(e.target.value):e.target.value;render()}
});
function qScores(rem,age,compound,wet,neutral,wear){
 const i='SMHI'.indexOf(compound);
 let h=[rem/44,age/25,...[0,1,2,3].map(k=>+(k===i)),+wet,+neutral,wear-1,+((i===3)!==wet),Math.max(0,age-[14,20,26,18][i])/8];
 for(let layer=0;layer<6;layer+=2){
    const matrix=DDQN.w[layer];
    const next=DDQN.w[layer+1].slice();
    for(let j=0;j<h.length;j++)for(let k=0;k<next.length;k++)next[k]+=matrix[j][k]*h[j];
    h=layer===4?next:next.map(v=>Math.max(0,v))
 }
 return h
}
function decide(car,rem,l,wet,sc,policy,wear,opt){
 const mismatch=(car.tyre==='I')!==wet;
 if(policy==='DDQN'){
    const qs=qScores(rem,car.age,car.tyre,wet,sc,wear);
    return ['',...'SMHI'][qs.indexOf(Math.max(...qs))]
 }
 if(policy==='Custom'&&l===opt.manual)return opt.compound;
 if(mismatch)return wet?'I':rem<=14?'S':'H';
 if(policy==='Custom'&&l<opt.manual)return '';
 return !wet&&car.age>=({S:14,M:20,H:26,I:18}[car.tyre])&&rem>4?(rem<=14?'S':'H'):''
}
function runTwin(opt,focus,policy,anchor=null){
 const first=anchor?anchor.lap:0,finish=anchor?.finish??44;
 const roster=anchor?.finish?anchor.rows.map(r=>r.code):C;
 const cars=roster.map((name,j)=>{
    const r=anchor?.rows[j]||F[0].rows[j];
    return {name,j,team:r.team??String(j>>1),rank:anchor?r.rank:r.grid,elapsed:anchor?r.gap:r.grid*.24,age:anchor?r.age:0,
      tyre:anchor?r.tyre:['S','M','H'][r.grid%3],fuel:6.08+1.68*(finish-first),battery:2.4,stops:anchor?r.stops:0,
      form:anchor?bound(r.pace,-1.2,1.2):(r.grid-10.5)*.064,done:first,out:false,queue:0,delay:0}
 });
 const frames=[];
 let previousWet=anchor?.rain??false;
 for(let l=first+1;l<=finish;l++){
    const wet=opt.weather==='Dry'?false:opt.weather==='Rain'?true:opt.weather==='Hold'?!!anchor?.rain:l>=26&&l<=33;
    const sc=opt.caution==='Lap 15'?l>=15&&l<=17:opt.caution==='Lap 30'?l>=30&&l<=32:false;
    const before=cars.filter(c=>!c.out).sort((x,y)=>x.rank-y.rank);
    const events=[];const rem=finish+1-l;
    if(wet!==previousWet)events.push(wet?'Rain begins':'Rain ends');
    previousWet=wet;
    if(sc)events.push('Safety car');
    const lead=before[0]?.elapsed||0;
    const plans=cars.map((c,j)=>{
        const rng=generator(opt.seed*8791+l*7919+j*509);
        const wear=(j===focus?opt.wear/100:1)*(.94+.012*(j%11));
        const pit=c.out?'':decide(c,rem,l,wet,sc,j===focus?policy:'Rule',wear,opt);
        return {pit,wear,service:2.18+.82*rng(),noise:(rng()+rng()+rng()-1.5)*.77,incident:rng(),traffic:rng(),wait:0,
                started:c.elapsed,pass:rng()}
    });
    const boxes=new Map();
    for(const car of cars){
        if(!plans[car.j].pit)continue;
        if(!boxes.has(car.team))boxes.set(car.team,[]);
        boxes.get(car.team).push(plans[car.j])
    }
    for(const pair of boxes.values()){
        const waits=queueBox(pair.map(p=>p.started),pair.map(p=>p.service));
        pair.forEach((p,k)=>p.wait=waits[k])
    }
    const entries=plans.filter(p=>p.pit).length;
    for(let index=0;index<before.length;index++){
        const car=before[index],j=car.j,p=plans[j],me=j===focus;
        car.pit='';car.wait=0;car.last=null;car.sectors=[];
        const setup=me?opt.setup:'Balanced';
        if(opt.retire==='On'&&p.incident<.0014+(wet?.001:0)+(car.age>24?.0009:0)){
            car.out=true;events.push(car.name+' retired');continue
        }
        if(p.pit){
            car.tyre=p.pit;car.age=0;car.stops++;car.pit=p.pit;car.wait=p.wait;car.queue+=p.wait;
            events.push(car.name+' → '+p.pit+(p.wait>0?' (queued)':''))
        }
        car.age++;
        const t='SMHI'.indexOf(car.tyre);
        const rubber=[-.58,-.25,.05,0][t]+p.wear*([.082,.048,.032,.052][t]*car.age+.1*Math.max(0,car.age-[14,20,26,18][t])**2);
        const mismatch=(wet!==(t===3))?(wet?6:3):0;
        const front=index?before[index-1]:null;
        const gap=front?p.started-plans[front.j].started:100;
        const dirty=gap<1.25&&!sc&&!p.pit?.20*(1-gap/1.25):0;
        const [straight,corner]=setup==='Low drag'?[-.24,.19]:setup==='High load'?[.29,-.20]:[0,0];
        const pitLoss=p.pit?(sc?10:18)+p.service+p.wait+.45+Math.max(0,entries-3)*.065*p.traffic:0;
        const baseline=86.2+car.form+car.fuel*.027+rubber+mismatch+(wet?6.5:0)+p.noise+dirty;
        const startE=car.battery;
        let stored=0,used=0;
        for(let s=0;s<3;s++){
            const recovered=Math.min((sc?.36:wet?.65:.87)*[.91,1.08,1.10][s],3.68-car.battery);
            car.battery+=recovered;stored+=recovered;
            const draw=Math.min(car.battery-.48,(me?opt.energy/100:.70)*[1.42,1.30,1.52][s]*(sc?.30:1));
            car.battery-=draw;used+=draw;
            const weight=[.31,.39,.30][s];
            const aero=s===0?straight:corner*(wet?1.38:1);
            car.sectors.push((sc?111*weight+.02*index:baseline*weight+aero-.18*draw*.91)+(s===2?pitLoss:0));
        }
        car.stored=stored;car.draw=used;car.startE=startE;
        car.fuel-=sc?.83:wet?1.46:1.68;
        car.last=sum(car.sectors);car.elapsed=p.started+car.last;car.delay+=pitLoss;car.done=l;
        if(sc){
            const bunch=Math.min(30,Math.max(0,(p.started-lead)-index*.65)*.34);
            car.elapsed-=bunch;car.last-=bunch;
            for(let s=0;s<3;s++)car.sectors[s]-=bunch*[.31,.39,.30][s];
        }
        // Resolve a close battle against the just simulated car ahead, excluding pit cycles.
        if(front&&!front.out&&!front.pit&&!car.pit&&car.elapsed<front.elapsed){
            const blocked=sc||p.pass>(wet?.31:.58);
            if(blocked){
                const hold=front.elapsed+.16-car.elapsed;
                car.elapsed+=hold;car.last+=hold;car.sectors[2]+=hold;
            }else events.push(car.name+' past '+front.name)
        }
    }
    const ordered=cars.slice().sort((u,v)=>Number(u.out)-Number(v.out)||v.done-u.done||u.elapsed-v.elapsed);
    ordered.forEach((c,k)=>{c.rank=k+1;c.gap=c.elapsed-ordered[0].elapsed});
    frames.push({lap:l,wet,sc,events,rows:cars.map(c=>({...c,sectors:c.sectors.slice()}))})
 }
 return frames
}
function twinScreen(){
 const anchor=v4.anchor==='Replay'?F[lap-1]:null;
 const controls='<div class="row">'+pick4('anchor','Start',['Grid','Replay'])+pick4('policy','Focus policy',['Rule','DDQN','Custom'])+pick4('weather','Weather',['Dry','Shower','Rain','Hold'])+pick4('caution','Safety car',['None','Lap 15','Lap 30'])+pick4('retire','Retirements',['On','Off'])+pick4('wear','Wear %',[80,90,100,110,120])+pick4('energy','Deploy %',[40,55,70,85,100])+pick4('setup','Aero',['Low drag','Balanced','High load'])+pick4('seed','Seed',[1,2,3,4,5,6,7,8,9,10])+
 (v4.policy==='Custom'?pick4('manual','Stop lap',Array.from({length:44},(_,i)=>i+1))+pick4('compound','Fit',['S','M','H','I']):'')+'</div>';
 const intro=card('Race twin · 20 cars · 44 laps',controls+'<p>Grid runs the whole fictional GP. Replay starts after the selected lap, using only its observed state and assumed fuel and charge. The forecast below always extends to the finish. Hold keeps the starting weather. Shower spans L26–33.</p>');
 if(anchor&&lap===44)return intro+card('No remaining laps','Choose an earlier cut or Grid.');
 const run=runTwin(v4,a,v4.policy,anchor),ref=runTwin(v4,a,'Rule',anchor);
 const last=run.at(-1),focus=last.rows[a],other=ref.at(-1).rows[a];
 const point=anchor?run[0]:run[lap-1],ins=point.rows[a];
 const outcome=c=>c.out?'DNF':'P'+c.rank;
 const byRank=last.rows.slice().sort((x,y)=>x.rank-y.rank);
 return intro+grid(card('Forecast · '+C[a]+' at the finish',stats([['Selected',outcome(focus)],['Rule',outcome(other)],['Loss vs rule',focus.out||other.out?'—':(focus.elapsed-other.elapsed).toFixed(2)+'s'],['Stops',focus.stops]])+
 '<p>Paired seed. Only the focus policy differs between the two paths. DDQN was trained on a single car. Custom requests the chosen stop once, with weather changes and the default rule afterwards. A past request is ignored.</p>'+
 table('Car|Result|Gap s|Stops|Box wait|SoC',byRank.map(c=>[c.name,outcome(c),c.out?'—':fmt(c.gap),c.stops,c.queue.toFixed(2),pct(c.battery/4)]))),
 card('Snapshot · L'+point.lap+' · '+C[a],stats([['Position',outcome(ins)],['Tyre',ins.tyre+' '+ins.age],['Fuel kg',ins.fuel.toFixed(1)],['SoC',pct(ins.battery/4)]])+
 '<p>'+(point.sc?'Safety car':'Green')+' · '+(point.wet?'Wet':'Dry')+' · '+(ins.out?'Retired':ins.sectors.map((s,i)=>'S'+(i+1)+' '+fmt(s)).join(' / '))+'</p><small>Educational reduced-order simulation. Track and energy coefficients are assumptions. No claim of fidelity to a real team.</small>')+
 card('Strategy trace · '+C[a],'<div class="scroll">'+table('Lap|Pos|Tyre|Pit|Time|SoC|Flags',run.map(f=>{const c=f.rows[a];return [f.lap,outcome(c),c.tyre+' '+c.age,c.pit||'—',c.out?'—':fmt(c.last),pct(c.battery/4),[f.sc?'SC':'',f.wet?'Wet':''].join(' ')]}))+'</div>')+
 card('Event log','<div class="scroll">'+run.filter(f=>f.events.length).map(f=>'<div class="event">L'+f.lap+' · '+f.events.join(' · ')+'</div>').join('')+'</div>'))
}
function rlScreen(){
 const row=F[lap-1].rows[a];const wet=F[lap-1].rain;
 const qs=qScores(Math.max(1,44-lap),row.age,row.tyre,wet,F[lap-1].flag!=='GREEN',v4.wear/100);
 const best=qs.indexOf(Math.max(...qs));
 const out=lap===44?'<p>The race is finished.</p>':'<h3>Highest Q value · '+DDQN.actions[best]+'</h3>'+table('Action|Q value|Difference from best',qs.map((q,i)=>[DDQN.actions[i],fmt(q),fmt(q-qs[best])]));
 return grid(card('Double DQN · '+C[a]+' after L'+lap,pick4('wear','Wear %',[80,90,100,110,120])+out+
 '<p>Q values estimate discounted reward under the training simulator, in units of −20 seconds per reward unit. They are not probabilities. Current weather and flag are held for the decision. The agent cannot see the next lap.</p>'),
 card('512 unseen simulated races',table('Scenario|GPs|Δ s|Faster|Stops|Rule stops',Object.entries(DDQN.stats).map(([k,r])=>[k,r.n,r.delta.toFixed(2),pct(r.faster),r.policy_stops.toFixed(2),r.rule_stops.toFixed(2)]))+
 '<p>Δ = average agent time minus rule time. Positive is slower. The fixed rule remains the default. The test measures a single car over 44 laps. The twin adds other cars, traffic and battery state.</p><p>Network 11 → 48 → 32 → 5. Replay buffer, epsilon-greedy actions, delayed target network and terminal masking. No real race training.</p>'))
}
