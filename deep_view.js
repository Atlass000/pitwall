'use strict';
let policyIndex=0;
function policyView(){
 const {report,rows}=POLICY_LAB, r=rows[policyIndex],res=report.results;
 const scores=card('When should a driver pit?', '<p>A neural network learned from 16,000 decisions solved by dynamic programming. Explore 720 new fictional states, ordered by the largest expected time lost by the network.</p>'+
    table('Method|First choice match|Mean loss s|Worst s',[['Network',pct(res.network.agreement),fmt(res.network.mean_regret_s),fmt(res.network.worst_regret_s)],['Age rule',pct(res.fixed.agreement),fmt(res.fixed.mean_regret_s),fmt(res.fixed.worst_regret_s)]])+
    '<p>Each car starts on mediums. One optional change to soft or hard is allowed. No traffic, rain, tyre inventory or race regulations. The objective is minimum expected time.</p>'+
    '<h3>Case '+(policyIndex+1)+' of '+rows.length+'</h3><div class="row"><button id="polPrev">Previous</button><input id="polSeek" aria-label="Case number" type="range" min="0" max="719" value="'+policyIndex+'"><button id="polNext">Next</button></div>');
 const state=card('Scenario #'+r.scenario+' · '+(r.neutral?'Neutralised':'Green flag'),stats([['Laps left',r.horizon],['Tyre age',r.age],['Wear ×',r.wear_multiplier.toFixed(2)],['Pit loss s',(r.lane_loss-r.neutral*r.neutral_discount).toFixed(1)]])+
    '<p>Next-lap chance of a caution from green is '+pct(r.caution_onset)+'. A current caution continues with probability '+pct(r.caution_continues)+'.</p>'+
    table('First action|Expected time cost s',[['Wait one lap',fmt(r.wait_s)],['Change to soft',fmt(r.soft_s)],['Change to hard',fmt(r.hard_s)]])+
    '<p>Each cost assumes optimal later decisions. These are seconds relative to a shared pace baseline. Lower is better.</p>'+
    table('Method|First action|Full policy loss s',[['Optimizer',r.teacher,'0.000'],['Network',r.network,fmt(r.network_regret_s)],['Age rule',r.fixed,fmt(r.fixed_regret_s)]])+
    '<p>Full policy loss follows each method on every later decision, even after a correct first call. The optimizer only knows this simplified world.</p>');
 return grid(scores,state)
}
document.addEventListener('click',e=>{
 if(e.target.id==='polPrev'||e.target.id==='polNext'){
    policyIndex=(policyIndex+(e.target.id==='polNext'?1:719))%720;render()
 }
});
document.addEventListener('change',e=>{if(e.target.id==='polSeek'){policyIndex=+e.target.value;render()}});
// Computed on simulated events only. No link to the archive importer.
function deepView(){
 const {report,race}=EXPERIMENTS;
 const names=['GRU','TCN','Attention','Blend'],t=Math.min(lap,43)-1;
 const metrics=report.metrics,delta=report.delta_vs_gru;
 const trajectories=names.map(n=>[n,race[n].win.slice(0,t+1).map(row=>100*row[a])]);
 const first=race.TCN.first[t][a],tyreVector=race.TCN.compound[t][a];
 const h=Math.min(5,43-t);
 const chance=Math.min(1,first.reduce((x,y)=>x+y,0));
 let cumulative=0;
 const windows=first.slice(0,h).map((v,k)=>['L'+(t+2+k),pct(v),pct(Math.min(1,cumulative+=v))]);
 const spread=trajectories.slice(0,3).map(v=>v[1].at(-1));
 const heading=lap===44?'Final forecast from L43 · result excluded':'Forecast at L'+lap;
 const r=card(C[a]+' · '+heading,chart(trajectories,0,100,43,'lap','%')+
    stats([['GRU win',pct(spread[0]/100)],['Blend win',pct(race.Blend.win[t][a])],['Range · pp',(Math.max(...spread)-Math.min(...spread)).toFixed(1)],['Pit ≤ '+h+'L',pct(chance)]])+
    '<p>Range is the gap between the three neural forecasts in percentage points. The blend averages them. Agreement does not guarantee accuracy.</p>');
 const pits=card('TCN · first pit window',table('Lap|First stop here|By this lap',windows)+
    '<p>Chance of staying out through L'+(t+1+h)+' &nbsp; <b>'+pct(1-chance)+'</b></p>'+
    '<h3>Next compound if a stop occurs within the window</h3>'+
    table('Soft|Medium|Hard|Intermediate',[tyreVector.map(pct)])+
    '<p>Compound labels come from scripted tyre choices. The model does not know which sets a real team has available.</p>');
 const scores=card('Benchmark · 60 unseen simulated GPs',table('Model|Win loss ↓|Pit 1 ↓|Pit 5 ↓|Tyre ↑',Object.keys(metrics).map(n=>{
   const v=metrics[n].metrics;return [n,fmt(v.log_loss),v.pit1_brier.toFixed(4),v.pit5_brier==null?'—':fmt(v.pit5_brier),pct(v.compound_accuracy)]
 }))+'<p>Winner log loss and pit Brier scores are better when lower. Tyre accuracy is conditional on a first stop within five laps. Rank uses constant training priors for non-win tasks. Separate sample from Model check.</p>'+
 '<h3>Win loss difference from GRU · 95% bootstrap interval</h3>'+
 table('Model|Mean|Low|High|GPs better',Object.entries(delta).map(([k,v])=>[k,fmt(v.mean),fmt(v.lower),fmt(v.upper),v.better_races+'/60']))+
 '<p>Negative favours the comparison model. Each resample draws whole races. The interval covers simulation variation only.</p>');
 const cal=card('When the blend picks a favourite',table('Confidence|Ticks|Predicted|Won',metrics.Blend.calibration.map(r=>[r.low+'–'+(r.low+10)+'%',r.n,pct(r.expected),pct(r.observed)]))+
    '<p>For each lap we check if the driver given the highest chance eventually won. Predictions from one race are correlated.</p>');
 return grid(r+pits,scores+cal)
}

let strategyWait=2,scenarioWeather='current',trafficCost=1.5;
function scenario(rivalMass,focus,rival,horizon,wait,pitLoss,traffic,wet,seed,draws=2500){
 // Common random inputs across both actions within one draw.
 let state=seed>>>0;
 function random(){state=(Math.imul(1664525,state)+1013904223)>>>0;return (state+.5)/4294967296}
 function gaussian(){return Math.sqrt(-2*Math.log(random()))*Math.cos(2*Math.PI*random())}
 const aSlope={S:.082,M:.048,H:.032,I:.052},start={S:-.58,M:-.25,H:.05,I:0},limit={S:14,M:20,H:26,I:23};
 const fresh=wet?'I':'S';
 function cost(c,age,wear){
    return start[c]+aSlope[c]*age*wear+.11*Math.max(0,age-limit[c])**2+(wet!==(c==='I')?3:0)
 }
 function path(r,at,wear,service,warmup,trafficAtStop){
    let val=r.gap;
    // Relative running cost changes from the currently observed pace.
    const base=cost(r.tyre,r.age,wear);
    for(let k=1;k<=horizon;k++){
       const boxed=k>=at;
       val+=r.pace+cost(boxed?fresh:r.tyre,boxed?k-at+1:r.age+k,wear)-base;
       if(at===k)val+=pitLoss+service+warmup+trafficAtStop;
    }
    return val
 }
 const differences=[];let aheadNow=0,aheadLater=0,better=0,total=0,ties=0;
 for(let i=0;i<draws;i++){
    let u=random(),opp=Infinity;
    for(let k=0;k<horizon;k++){u-=rivalMass[k];if(u<=0){opp=k+1;break}}
    const w=Math.max(.3,1+.2*gaussian()),service=.32*gaussian(),warm=Math.max(0,.75+.35*gaussian());
    const common=.32*Math.sqrt(horizon)*gaussian();
    const trafficByLap=Array.from({length:horizon},()=>random()<.35?random()*traffic:0);
    const now=path(focus,1,w,service,warm,trafficByLap[0])+common;
    const later=path(focus,wait+1,w,service,warm,trafficByLap[wait]??0)+common;
    const rivalTime=path(rival,opp,Math.max(.3,1+.2*gaussian()),.32*gaussian(),Math.max(0,.75+.35*gaussian()),random()<.35?random()*traffic:0)+.32*Math.sqrt(horizon)*gaussian();
    aheadNow+=+(now<rivalTime);aheadLater+=+(later<rivalTime);
    const diff=later-now;differences.push(diff);total+=diff;better+=+(diff>0);ties+=+(diff===0)
 }
 differences.sort((x,y)=>x-y);
 return {aheadNow:aheadNow/draws,aheadLater:aheadLater/draws,better:better/draws,ties:ties/draws,
         mean:total/draws,low:differences[Math.floor(.1*draws)],high:differences[Math.floor(.9*draws)]}
}

function strategyView(){
 if(lap===44)return card('Strategy test','The race is over. Scrub to an earlier lap to compare two decisions.');
 if(a===b)return card('Strategy test','Select a different rival to run the comparison.');
 const f=F[lap-1],r=f.rows[a],op=f.rows[b],h=Math.min(5,44-lap),wait=Math.min(h,strategyWait);
 const mass=EXPERIMENTS.race.TCN.first[lap-1][b];
 const neutral=scenarioWeather==='current'?f.flag!=='GREEN':scenarioWeather==='neutral';
 const loss=neutral?12.6:20.6;
 const sim=scenario(mass,r,op,h,wait,loss,trafficCost,f.rain,10000+lap*410+a*20+b);
 const label=wait===h?'Stay out through L'+(lap+h):'Stop on L'+(lap+wait+1);
 const menu=(id,options,current)=>'<select id="'+id+'" aria-label="'+id+'">'+options.map(([value,label])=>'<option value="'+value+'" '+(value===current?'selected':'')+'>'+label+'</option>').join('')+'</select>';
 const left=card('Paired pit strategy · '+C[a]+' vs '+C[b],'<p>Compare two plans from the end of lap '+lap+'. Each uses the same 2,500 sets of random conditions through L'+(lap+h)+'.</p>'+
    '<h3>Alternative to stopping on L'+(lap+1)+'</h3>'+menu('strategyWait',Array.from({length:h},(_,i)=>[i+1,i+1===h?'Stay out for '+h+' laps':'Wait '+(i+1)+' lap(s)']),wait)+
    '<h3>Pit loss assumption</h3>'+menu('scenarioWeather',[['current','Use current flag'],['green','Green · 20.6 s'],['neutral','Neutralised · 12.6 s']],scenarioWeather)+
    '<h3>Maximum traffic delay per stop</h3>'+menu('trafficCost',[0,1.5,3,5].map(v=>[v,v+' seconds']),trafficCost)+
    '<p>Weather stays '+(f.rain?'wet':'dry')+'. New tyres are '+(f.rain?'intermediate':'soft')+'. The assumed lane loss is '+loss+' seconds plus a random service adjustment, warm-up and traffic.</p>');
 const right=card('Position at the horizon · L'+(lap+h),table('Plan|Chance ahead of '+C[b],[['Stop on L'+(lap+1),pct(sim.aheadNow)],[label,pct(sim.aheadLater)]])+
    '<h3>Alternative time minus immediate stop</h3>'+stats([['Mean · s',sim.mean.toFixed(2)],['10th pct · s',sim.low.toFixed(2)],['90th pct · s',sim.high.toFixed(2)],['Now faster',pct(sim.better)]])+
    '<p>Positive seconds favour the immediate stop. Percentiles describe simulated outcomes. A car staying out can still owe a stop after the horizon.</p>')+
    card('What this scenario assumes','<p>Rival pit chance through L'+(lap+h)+' is <b>'+pct(mass.slice(0,h).reduce((x,y)=>x+y,0))+'</b> from the TCN. Its decision is held fixed across your two plans. Changing lane loss does not retrain the rival model.</p><p>At most one stop each. Relative time determines order. No blocking, team orders, tyre inventory checks or future safety-car transitions. This is a sensitivity test, not a race-winning recommendation.</p>');
 return grid(left,right)
}
document.addEventListener('change',e=>{
 const id=e.target.id;
 if(id==='strategyWait')strategyWait=+e.target.value;
 else if(id==='scenarioWeather')scenarioWeather=e.target.value;
 else if(id==='trafficCost')trafficCost=+e.target.value;
 else return;
 render()
});
