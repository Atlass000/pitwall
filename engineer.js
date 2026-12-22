'use strict';
// A small, offline text classifier routes questions to functions grounded in the selected lap.
const engineerExamples={
 winner:'win winner winning chance probability leader race forecast podium finish strongest favourite favorite leading odds',
 pit:'tyre tire stop pit box change compound window when should strategy undercut overcut wear degradation tyres tires',
 alert:'safety car caution flag yellow red weather rain track temperature neutralised neutralized conditions wet dry',
 failure:'mechanical failure retirement retire dnf reliability breakdown engine problem risk damage',
 duel:'overtake pass battle catch rival gap close ahead behind overtake duel',
 reason:'why explain explanation shap influence factors prediction reason contribution feature attribution',
 teammate:'teammate team mate compare comparison faster paired performance pace teammate delta sector sectors',
 title:'title championship points standings constructor constructors season wdc wcc champion'
};
const tokenize=s=>s.toLowerCase().match(/[a-z]+/g)||[];
function intent(text){
 if(/\b(why|shap|explain|attribution)\b/i.test(text))return 'reason';
 const docs=Object.entries(engineerExamples).map(([k,v])=>[k,tokenize(v)]);
 const vocab=new Set(docs.flatMap(d=>d[1]));
 const tokens=tokenize(text).filter(v=>vocab.has(v));
 if(!tokens.length)return 'unknown';
 const scores=docs.map(([k,d])=>[k,sum(tokens.map(t=>Math.log((.1+d.filter(w=>w===t).length)/(.1*vocab.size+d.length))))]);
 return scores.sort((u,v)=>v[1]-u[1])[0][0]
}
let question='Why did the forecast change?';
document.addEventListener('focusin',e=>{if(e.target.id==='askText')stop()});
function engineerAnswer(q){
 const f=F[lap-1],ctx=riskContext(f),r=f.rows[a],id=C[a],k=intent(q),t=Math.min(lap,43)-1;
 const last=F[Math.max(0,lap-2)].rows[a].win;
 const change=(r.win-last)*100;
 if(k==='unknown')return 'I can answer questions about the selected driver, rival, weather, pit window, risk, teammates or title. I cannot access team radio or external race reports.';
 if(k==='winner')return id+' is P'+r.rank+' with '+pct(r.win)+' on the timing tower. '+(lap===44?'The classification is final.':'The neural average is '+pct(EXPERIMENTS.race.Blend.win[t][a])+'.')+' Source · Race control and Deep learning.';
 if(k==='title')return id+' has '+f.projected[a]+' provisional points. Its title chance is '+pct(f.wdc[a])+' and '+T[a>>1]+' has '+pct(f.wcc[a>>1])+'. Source · Championship, original season simulation.';
 if(k==='teammate'){
    const times=teammateStats(a,a^1,lap).times;
    return times.length?id+' averages '+fmt(Math.abs(avg(times)))+' s '+(avg(times)<0?'faster':'slower')+' than '+C[a^1]+' across '+times.length+' matched laps. Source · Driver lab.':'No clean paired laps yet.'
 }
 if(k==='reason'){
    if(lap===44)return 'The final frame reports the result. Select lap 43 to inspect the last GRU forecast.';
    const rows=CIRCUIT_MODELS.shap,delta=rows[t][a].map((v,j)=>v-(t?rows[t-1][a][j]:0));
    const top=delta.map((v,j)=>[CIRCUIT_MODELS.groups[j],v]).sort((x,y)=>Math.abs(y[1])-Math.abs(x[1]))[0];
    return id+' moved '+(t?change:100*(r.win-.05)).toFixed(2)+' percentage points '+(t?'since last lap':'from the equal prior')+'. Largest attribution change · '+top[0]+' ('+(100*top[1]).toFixed(2)+' pp). This explains model movement only. Source · SHAP.'
 }
 if(!ctx.h)return 'The race has ended. Go back one lap for the last forecast.';
 if(k==='pit'){
    const p=stopPlans(f,a,b,800),risk=sum(EXPERIMENTS.race.TCN.first[t][a]);
    return id+' has '+pct(risk)+' first-stop probability over the next '+Math.min(5,44-lap)+' laps.'+(p?' Lowest expected time in the current '+p.n+'-lap scenario · '+p.strategies[0].name+'. This ignores future obligations.':' Choose a distinct rival for a strategy comparison.')+' Source · TCN and Pit planner.'
 }
 if(k==='failure')return id+' · mechanical '+pct(ctx.drivers[a].mech)+', combined DNF '+pct(ctx.drivers[a].dnf)+' over '+ctx.h+' laps. Source · synthetic stress model, '+CIRCUIT_MODELS.tracks[lab.track].name+'.';
 if(k==='duel'){
    const p=ctx.pairs.find(p=>(p.i===a&&p.j===b)||(p.j===a&&p.i===b));
    return p?C[p.i]+' trails '+C[p.j]+' by '+fmt(p.gap)+' s. Conditional pass chance '+pct(p.chance)+' over '+ctx.h+' laps. Source · Race forecast, '+CIRCUIT_MODELS.tracks[lab.track].name+'.':'Choose a different rival.'
 }
 return f.flag+' · '+(f.rain?'raining':'dry')+' · '+f.track+' °C track. '+(ctx.sc===null?'Safety car already active.':'New safety-car scenario probability '+pct(ctx.sc)+' over '+ctx.h+' laps.')+' Source · simulated conditions and scenario model.'
}
function engineerView(){
 const samples=['Who can win?','Why did the forecast change?','When should we pit?','Can we pass the rival?','Safety car risk?','Mechanical failure?','Compare teammate pace','Title chances?'];
 return grid(card('Race engineer · '+C[a]+' at L'+lap,'<form id="askForm"><div class="row"><input id="askText" aria-label="Ask the engineer" maxlength="220" value="'+esc(question)+'"><button>Ask</button></div></form><p>Answers follow the selected focus and rival. Use the selectors above to change cars.</p><div class="response">'+esc(engineerAnswer(question))+'</div>'),
 card('Questions for this lap','<div class="row">'+samples.map(v=>'<button data-question="'+esc(v)+'">'+esc(v)+'</button>').join('')+'</div><p>Local English intent classifier with fixed vocabulary and calculated replies. No cloud model, team communications or live sensor access. Ask one question at a time.</p>'))
}
document.addEventListener('submit',e=>{if(e.target.id==='askForm'){e.preventDefault();question=$('askText').value.slice(0,220);stop();render()}});
document.addEventListener('click',e=>{if(e.target.dataset?.question){question=e.target.dataset.question;stop();render()}});
