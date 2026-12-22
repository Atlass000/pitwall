'use strict';
const pointsScale=[25,18,15,12,10,8,6,4,2,1];
let feed=null,feedIndex=0,feedError='',watching=false,lastSeq=-1,lastRead=0;
function checkedFeed(d){
 if(!Number.isSafeInteger(d.seq)||d.seq<0||typeof d.label!=='string'||d.label.length>90||!Array.isArray(d.entries)||d.entries.length<2||d.entries.length>36)throw Error('Check snapshot header');
 const list=d.entries;
 if(!list.every(r=>['code','team'].every(k=>typeof r[k]==='string'&&r[k].trim().length>0&&r[k].length<36)&&Number.isInteger(r.rank)&&r.rank>0&&r.rank<=list.length&&Number.isFinite(r.before)&&Math.abs(r.before)<1e5))throw Error('Check entries');
 if(['code','rank'].some(k=>new Set(list.map(x=>x[k])).size!==list.length))throw Error('Duplicate car or rank');
 return d
}
function titleScenarios(entries,idx,finish,left,paths=1200){
 const n=entries.length,order=entries.map((r,i)=>i).sort((i,j)=>entries[i].rank-entries[j].rank);
 const moved=order.filter(i=>i!==idx);
 moved.splice(finish-1,0,idx);
 const teams=[...new Set(entries.map(x=>x.team))],teamOf=entries.map(x=>teams.indexOf(x.team));
 const aggregate=values=>{const t=teams.map(()=>0);values.forEach((v,j)=>t[teamOf[j]]+=v);return t};
 const pre=entries.map(r=>r.before);
 const project=o=>pre.map((v,i)=>v+(pointsScale[o.indexOf(i)]||0));
 const base=project(order),after=project(moved),teamBefore=aggregate(base),teamAfter=aggregate(after);
 const tally=()=>({car:pre.map(()=>0),team:teams.map(()=>0)});
 const baseline=tally(),scenario=tally(),rand=generator(7213);
 function addWinner(v,counts){
    const high=Math.max(...v),ties=v.filter(x=>x===high).length;
    v.forEach((x,i)=>{if(x===high)counts[i]+=1/(paths*ties)})
 }
 for(let sample=0;sample<paths;sample++){
    const extra=pre.map(()=>0),ability=pre.map((v,i)=>Math.log(1+Math.max(0,v))*.45-.05*entries[i].rank);
    for(let gp=0;gp<left;gp++){
        const score=ability.map(v=>v-Math.log(-Math.log(rand())));
        [...order].sort((i,j)=>score[j]-score[i]).slice(0,10).forEach((j,k)=>extra[j]+=pointsScale[k])
    }
    for(const [pts,count] of [[base,baseline],[after,scenario]]){
        const total=pts.map((v,i)=>v+extra[i]);addWinner(total,count.car);addWinner(aggregate(total),count.team)
    }
 }
 return {base,after,teams,teamBefore,teamAfter,baseline,scenario,moved}
}
function titleView(){
 const entries=feed?feed.entries:C.map((code,j)=>({code,team:T[j>>1],rank:F[lap-1].rows[j].rank,before:RACE.points[j]}));
 const i=feed?feedIndex:a;
 const slot=Math.min(entries.length,lab.slot);
 const d=titleScenarios(entries,i,slot,lab.left);
 const controls='<div class="row">'+(feed?'<select id="feedIndex" aria-label="Scenario car">'+entries.map((r,j)=>'<option value="'+j+'" '+(j===i?'selected':'')+'>'+esc(r.code)+'</option>').join('')+'</select>':'<b>'+C[i]+'</b>')+selector('slot','Assume finish',entries.map((_,j)=>[j+1,'P'+(j+1)]))+selector('left','Later GPs',Array.from({length:25},(_,k)=>[k,k]))+'</div>';
 const source='<div class="row"><input id="titleFile" type="file" aria-label="Local standings snapshot" accept=".json"><button id="feedWatch">'+(watching?'Stop updates':'Watch local feed')+'</button><button id="feedReset">Reset to replay</button></div>';
 const panel=card(feed?'Imported order · '+esc(feed.label)+' · #'+feed.seq:'Live scenario · simulated L'+lap,controls+
    '<p>Compare current running order against one changed finish. Other cars move to fill the gap. Numbers recalculate as replay or file updates arrive.</p>'+source+
    '<p class="pit">'+esc(feedError)+(watching?' · '+(lastRead?'Last fresh record '+new Date(lastRead).toLocaleTimeString():'Awaiting snapshot'):'')+'</p>');
 function board(names,prior,after,counts,alt){
    const order=names.map((_,j)=>j).sort((i,j)=>after[j]-after[i]);
    return table('Name|As run|Scenario|Title|Δ pp',order.map(j=>[esc(names[j]),prior[j],after[j],pct(alt[j]),(100*(alt[j]-counts[j])).toFixed(1)]))
 }
 return grid(panel+card('Constructors',board(d.teams,d.teamBefore,d.teamAfter,d.baseline.team,d.scenario.team))+
 card('Assumptions','<p>Full points for the first ten, no sprints or penalties, team points summed from the entered drivers. Ties split title credit. The 1,200 paired paths use pre-race points and current rank as future strength proxies. These assumptions differ from Championship.</p><p>Watch requires the bundled local server and a separately supplied standings file. The imported order never updates the other tabs.</p>'),
 card('Drivers · '+(feed?'imported order, modeled titles':'replay'),board(entries.map(x=>x.code),d.base,d.after,d.baseline.car,d.scenario.car)))
}
function applyFeed(d){const car=feed?.entries[feedIndex]?.code;feed=checkedFeed(d);feedIndex=Math.max(0,feed.entries.findIndex(r=>r.code===car));lastSeq=d.seq;lastRead=Date.now();feedError=''}
document.addEventListener('change',async e=>{
 if(e.target.id==='titleFile'&&e.target.files.length){
    watching=false;
    try{if(e.target.files[0].size>50000)throw Error('50 KB limit');applyFeed(JSON.parse(await e.target.files[0].text()));stop()}catch(err){feedError=err.message}
 }else if(e.target.id==='feedIndex')feedIndex=+e.target.value;else return;
 render()
});
let feedGeneration=0;
async function pollFeed(gen){
 if(!watching||gen!==feedGeneration)return;
 try{
    const r=await fetch('/snapshot.json',{cache:'no-store',signal:AbortSignal.timeout(3000)});
    if(!r.ok)throw Error('Waiting for local/standings.json');
    const d=checkedFeed(await r.json());
    if(!watching||gen!==feedGeneration)return;
    if(d.seq>lastSeq)applyFeed(d);else if(Date.now()-lastRead>10000)feedError='Stale sequence · retaining last snapshot';
 }catch(err){feedError=err.message}
 if(watching&&gen===feedGeneration){if(tab===14)render();setTimeout(()=>pollFeed(gen),2000)}
}
document.addEventListener('click',e=>{
 if(e.target.id==='feedWatch'){
    if(location.hostname!=='127.0.0.1'||location.protocol!=='http:')feedError='Run python local_board.py and open its loopback address.';
    else{watching=!watching;feedGeneration++;if(watching){stop();lastSeq=-1;pollFeed(feedGeneration)}}
 }else if(e.target.id==='feedReset'){watching=false;feedGeneration++;feed=null;feedError='';lastSeq=-1}
 else return;
 render()
});
