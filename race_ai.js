'use strict';
// Five workspaces share one replay cut. All provider-derived inputs stay isolated.
const lab={track:0,rain:-1,congestion:4,stack:0,slot:1,left:4,angle:22,tilt:46,zoom:100,mode:'Track',speed:250,wing:1,harvest:60};
const sum=xs=>xs.reduce((u,v)=>u+v,0), avg=xs=>sum(xs)/Math.max(1,xs.length);
const bound=(v,l,h)=>Math.max(l,Math.min(h,v));
function generator(s){return ()=>{s=(Math.imul(1664525,s)+1013904223)>>>0;return (s+.5)/4294967296}}
function selector(key,label,opts){return '<label>'+label+' <select data-setting="'+key+'">'+opts.map(([k,v])=>'<option value="'+k+'" '+(lab[key]===k?'selected':'')+'>'+v+'</option>').join('')+'</select></label>'}
const circuitMenu=()=>selector('track','Scenario',CIRCUIT_MODELS.tracks.map((t,i)=>[i,t.name+' · '+t.style]));
function riskModel(kind,features){
 const w=CIRCUIT_MODELS.tracks[lab.track].models[kind].weights;
 return 1/(1+Math.exp(-w[0]-sum(features.map((x,k)=>x*w[k+1]))))
}
function riskContext(f){
 const ordered=[...f.rows].sort((x,y)=>x.rank-y.rank);
 const density=ordered.slice(1).filter((r,j)=>r.gap-ordered[j].gap<=1.5).length/(ordered.length-1);
 const wet=+f.rain,early=+(f.lap<=6),neutral=+(f.flag!=='GREEN'),recent=+F.slice(Math.max(0,f.lap-4),f.lap).some(g=>g.flag!=='GREEN');
 const h=Math.min(3,F.length-f.lap);
 const adjust=p=>1-(1-p)**(h/3);
 const sc=neutral?null:adjust(riskModel('safety3',[wet,density,early,recent]));
 const drivers=f.rows.map(r=>{
    const mech=adjust(riskModel('mechanical',[(f.track-25)/12,Math.min(1.8,r.age/20),f.lap/F.length,Math.min(4,r.stops)]));
    const incident=adjust(riskModel('incident',[wet,density,early,neutral]));
    return {mech,incident,dnf:1-(1-mech)*(1-incident)}
 });
 const pairs=[];
 for(let i=0;i<C.length;i++)for(let j=0;j<C.length;j++){
    const x=f.rows[i],y=f.rows[j];if(x.rank<=y.rank)continue;
    const edge=y.pace-x.pace,gap=x.gap-y.gap;
    const chance=adjust(riskModel('pass3',[gap,edge,x.rank-y.rank,bound((y.age-x.age)/20,-1,1),wet,neutral]));
    pairs.push({i,j,edge,gap,chance})
 }
 pairs.sort((x,y)=>y.chance-x.chance);
 return {h,sc,density,drivers,pairs}
}
function finishForecast(f,draws=1800){
 const rnd=generator(1124),ids=C.map((_,j)=>j);
 const forecast=ids.map(()=>({top:0,points:0,position:0,win:0}));
 const ended=f.lap===F.length;
 const p=ended?f.rows.map(r=>r.win):EXPERIMENTS.race.Blend.win[f.lap-1];
 for(let k=0;k<draws;k++){
    let u=rnd(),winner=0;while(winner<C.length-1&&u>p[winner])u-=p[winner++];
    const score=f.rows.map((r,j)=>j===winner?1e4:-r.rank-(1-f.lap/44)*(r.pace*1.8+3.2*Math.log(-Math.log(rnd()))));
    [...ids].sort((i,j)=>score[j]-score[i]).forEach((j,pos)=>{
        const row=forecast[j];row.top+=+(pos<3)/draws;row.points+=+(pos<10)/draws;row.position+=(pos+1)/draws
    });
 }
 forecast.forEach((x,j)=>x.win=p[j]);return forecast
}
function raceLab(){
 const f=F[lap-1],ctx=riskContext(f),res=finishForecast(f);
 const order=C.map((_,j)=>j).sort((i,j)=>res[i].position-res[j].position);
 const selected=ctx.pairs.find(v=>(v.i===a&&v.j===b)||(v.i===b&&v.j===a));
 const header=card('Race forecast · '+(ctx.h?'next '+ctx.h+' laps of risk':'classified result'),'<div class="row">'+circuitMenu()+'</div>'+
 stats([['New safety car',ctx.sc===null?'Active':pct(ctx.sc)],['Close gaps',pct(ctx.density)],[C[a]+' DNF',pct(ctx.drivers[a].dnf)],['Mechanical',pct(ctx.drivers[a].mech)]])+
 '<p>The circuit selector changes the risk models only. All three are fictional. Retirement estimates are separate stress scenarios. This replay has no actual retirements.</p>');
 const rankTable=card('Projected finish · 1,800 paths',table('Car|Win|Podium|Top 10|Mean pos|DNF|Mech',order.map(j=>[C[j],pct(res[j].win),pct(res[j].top),pct(res[j].points),res[j].position.toFixed(1),pct(ctx.drivers[j].dnf),pct(ctx.drivers[j].mech)]),order)+
 '<small>Win uses the three-model blend until the finish. Remaining places use noisy current order and pace. Each path assigns exactly three podium places. DNF stress probabilities are excluded from these paths.</small>');
 const battle=card('Every pairing · '+ctx.pairs.length+' duels',(selected?'<h3>'+C[selected.i]+' to pass '+C[selected.j]+' · '+pct(selected.chance)+'</h3>':'<p>Choose two different drivers.</p>')+
 '<p>Trailing car to pass the leading car within '+ctx.h+' laps if both stay on track. The model uses gap, age, pace, position distance, rain and caution state.</p><div class="scroll">'+table('Chaser|Target|Gap s|Edge s|Pass',ctx.pairs.map(v=>[C[v.i],C[v.j],fmt(v.gap),fmt(v.edge),pct(v.chance)]))+'</div>');
 const valid=card('Circuit models · synthetic test',table('Target|Brier ↓|Prior ↓',Object.entries(CIRCUIT_MODELS.tracks[lab.track].models).map(([name,v])=>[name,v.brier.toFixed(5),v.prior_brier.toFixed(5)]))+
 '<p>10,000 held-out scenarios per target and track. Caution and reliability improvements over base rates are small. No live probability is implied.</p>');
 return grid(header+rankTable,battle+valid)
}
function explainView(){
 const t=Math.min(43,lap)-1,model=CIRCUIT_MODELS;
 function block(j){
    const vals=model.shap[t][j],p=F[t].rows[j].win;
    return card(C[j]+' · '+pct(p)+' win probability','<p>Reference '+pct(1/C.length)+' · original GRU · L'+(t+1)+'</p>'+
    model.groups.map((name,k)=>[name,vals[k]]).sort((u,v)=>Math.abs(v[1])-Math.abs(u[1])).map(([name,v])=>
      '<div class="attribution"><span>'+name+'</span><div class="scale"><i style="background:'+(v>=0?'#c2f76c':'#ffa98a')+';width:'+Math.min(50,Math.abs(v)*50)+'%;'+(v>=0?'left':'right')+':50%"></i></div><b>'+(v>=0?'+':'')+(100*v).toFixed(2)+' pp</b></div>').join('')+
    '<p>Reference plus contributions &nbsp; '+pct(1/C.length+sum(vals))+'</p>')
 }
 return grid(block(a),block(b))+card('Exact grouped SHAP · all 32 combinations','<p>Each group is switched on for all drivers across the observed lap history. Removed features use the field mean at that tick, with phase and weather reset to a dry, green start. Contributions explain this GRU prediction relative to that reference. They do not identify causes or explain the blend. At the finish the last pre-finish forecast is displayed.</p>')
}
document.addEventListener('change',e=>{
 const key=e.target.dataset?.setting;
 if(!key||!Object.hasOwn(lab,key))return;
 lab[key]=key==='mode'?e.target.value:+e.target.value;render()
});
