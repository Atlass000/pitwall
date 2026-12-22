'use strict';
const $=id=>document.getElementById(id), {codes:C,teams:T,frames:F,report:R}=RACE;
const modes=['Race control','Sectors','Tyres & pits','Session lab','Championship','Model check','Archive','Deep learning','Strategy test','Decision lab','Race forecast','Pit planner','Driver lab','SHAP','Title scenarios','3D engineering','Race engineer'];
modes.push('Network lab','Double DQN','Race twin','Historical test');
const palette=['#c2f76c','#67caff','#f5b264','#ed87d3','#a490fa'], color={S:'#ff7982',M:'#ffe178',H:'#f5f6fa',I:'#6fe3a3',W:'#63bbff'};
const pct=x=>x==null?'—':(100*x).toFixed(1)+'%', fmt=x=>Number(x).toFixed(3);
const card=(title,body)=>'<section class="card"><h2>'+title+'</h2>'+body+'</section>';
const grid=(l,r)=>'<div class="grid"><div class="stack">'+l+'</div><div class="stack">'+r+'</div></div>';
function table(head,body,drivers=[]){return '<table><thead><tr>'+head.split('|').map(h=>'<th>'+h+'</th>').join('')+'</tr></thead><tbody>'+body.map((r,k)=>'<tr '+(drivers[k]!=null?'data-car="'+drivers[k]+'" class="'+(drivers[k]===a?'selected':'')+'"':'')+'>'+r.map(c=>'<td>'+c+'</td>').join('')+'</tr>').join('')+'</tbody></table>'}
function stats(rows){return '<div class="stats">'+rows.map(([l,v])=>'<div><small>'+l+'</small><span class="metric">'+v+'</span></div>').join('')+'</div>'}
function chart(series,lo,hi,horizon,unit='lap',axis=''){
 const vals=series.flatMap(s=>s[1]);lo=lo??Math.floor(Math.min(...vals));hi=hi??Math.ceil(Math.max(...vals));hi=Math.max(lo+.001,hi);
 let x=i=>55+520*i/Math.max(1,horizon-1), y=v=>180-156*(v-lo)/(hi-lo);
 let s='<svg viewBox="0 0 595 212" role="img" aria-label="'+series.map(z=>z[0]).join(' versus ')+'">';
 for(let j=0;j<5;j++){let v=lo+(hi-lo)*j/4;s+='<path stroke="#28384b" d="M55 '+y(v)+'H580"/><text fill="#9bacbf" x="48" y="'+(y(v)+4)+'" text-anchor="end" font-size="12">'+v.toFixed(hi-lo<8?2:0)+axis+'</text>'}
 for(let j=0;j<5;j++){let i=Math.round((horizon-1)*j/4);s+='<text fill="#9bacbf" font-size="12" text-anchor="middle" x="'+x(i)+'" y="201">'+(unit==='lap'?'L'+(1+i):Math.round(100*i/(horizon-1))+'%')+'</text>'}
 series.forEach(([name,v],j)=>{s+='<polyline fill="none" stroke="'+palette[j]+'" stroke-width="2.4" points="'+v.map((u,i)=>x(i)+','+y(u)).join(' ')+'"/><circle r="3" fill="'+palette[j]+'" cx="'+x(v.length-1)+'" cy="'+y(v.at(-1))+'"/>'});
 return '<div class="row">'+series.map(([name,v],j)=>'<span style="color:'+palette[j]+'">● '+name+' &nbsp;'+v.at(-1).toFixed(2)+axis+'</span>').join('')+'</div>'+s+'</svg>'
}
let lap=16,a=0,b=1,tab=0,timer=null,session='Q',delay=1;
const tyre=r=>'<span class="tyre" style="color:'+color[r.tyre]+'">'+r.tyre+' '+r.age+'</span>';
function sessionLab(){
 // Independent illustrative traces. No real team signals.
 const samples=Array.from({length:201},(_,i)=>i/200);
 function trace(j){
  const idx=['FP1','FP2','FP3','Q'].indexOf(session), waves=samples.map(d=>Math.pow(Math.sin(15*d+j*.018),6)*.8+Math.pow(Math.sin(31*d+.1*j),8)*.23);
  const speed=waves.map(v=>320-161*v-j*.6-(3-idx)*3);
  const brake=speed.map((v,i)=>+(speed[Math.max(0,i-1)]-v>9));
  const throttle=brake.map((v,i)=>v?0:Math.max(0,100-90*waves[i]));
  let time=0;speed.slice(1).forEach((v,i)=>time+=2*25*3.6/(speed[i]+v));
  return {speed,brake,throttle,time,braking:100*brake.reduce((s,v)=>s+v)/brake.length};
 }
 let cars=[a,b].map(trace);
 const line=(key,high)=>chart(cars.map((z,i)=>[C[[a,b][i]],z[key]]),0,high,201,'distance');
 return grid(card('Practice & qualifying · illustrative best-lap traces','<div class="row">'+['FP1','FP2','FP3','Q'].map(k=>'<button data-session="'+k+'" class="'+(k===session?'on':'')+'">'+k+'</button>').join('')+'</div><p>One generated 5 km reference lap per car and session. Horizontal axis shows distance. This fixture does not feed the GRU.</p>'+table('Driver|Time (s)|Peak km/h|Brake samples|Full throttle',cars.map((v,i)=>[C[[a,b][i]],fmt(v.time),Math.max(...v.speed).toFixed(1),pct(v.braking/100),pct(v.throttle.filter(k=>k>95).length/201)]))+'<h3>Speed · km/h</h3>'+line('speed',350)),card('Driver fingerprint · comparison','<h3>Throttle · %</h3>'+line('throttle',100)+'<h3>Brake switch · 0 / 1</h3>'+line('brake',1)+'<small>Brake is a binary signal. No hydraulic pressure, steering or battery data is implied.</small>'))
}
function render(){
 const f=F[lap-1],rows=f.rows,hist=F.slice(0,lap),order=C.map((_,i)=>i).sort((i,j)=>rows[i].rank-rows[j].rank);
 $('seek').value=lap;$('lap').textContent='L '+lap+' / '+F.length;
 $('weather').innerHTML='<b style="color:'+(f.flag==='GREEN'?palette[0]:palette[2])+'">'+f.flag+'</b> &nbsp; '+(f.rain?'Rain':'Dry')+' · Track '+f.track+'°C · Air '+f.air+'°C';
 $('teams').textContent=T[a>>1]+' vs '+T[b>>1];$('a').value=a;$('b').value=b;
 $('tabs').innerHTML=modes.map((m,i)=>'<button data-tab="'+i+'" class="'+(i===tab?'on':'')+'">'+m+'</button>').join('');
 const pair=(fn)=>[a,b].map(j=>[C[j],hist.map(t=>fn(t.rows[j]))]);
 const activeTab=$('tabs').querySelector?.('button.on');
 if(activeTab&&$('tabs').scrollWidth>$('tabs').clientWidth){
    const nav=$('tabs'),rect=activeTab.getBoundingClientRect(),bounds=nav.getBoundingClientRect();
    if(rect.left<bounds.left||rect.right>bounds.right)nav.scrollLeft+=rect.left-bounds.left-8;
 }
 $('view').setAttribute?.('data-panel',String(tab));
 const reviewing=tab===6||tab===9||tab===20;
 $('play').parentElement.style.display=reviewing?'none':'';
 $('teams').parentElement.style.display=reviewing?'none':'';
 $('brand').textContent=reviewing?'Local session review · no forecasts':'Round 13 of 17 · Meridian GP · 20 cars · Offline replay';
 $('badge').textContent=reviewing?'ARCHIVE • OFFLINE':'SIMULATED DATA • NO LIVE FEED';
 $('notice').style.display=reviewing?'none':'';
 if(tab===9){stop();$('brand').textContent='Decision lab · independent synthetic scenarios';$('badge').textContent='SIMULATION • OFFLINE';$('view').innerHTML=policyView();return}
 if(tab>=10&&tab<=16){
    const views=[raceLab,planView,fingerprintsView,explainView,titleView,engineeringView,engineerView];
    if(tab===14&&feed){
        $('play').parentElement.style.display='none';$('teams').parentElement.style.display='none';$('notice').style.display='none';
        $('brand').textContent='Local standings · modeled season';$('badge').textContent=watching?'LOCAL SOURCE • WATCHING':'LOCAL SNAPSHOT';
    }
    if(tab===12&&importedFingerprints)$('badge').textContent='SIMULATED RACE • IMPORTED TRACES';
    $('view').innerHTML=views[tab-10]();return
 }
 if(tab===20){stop();$('brand').textContent='Historical evaluation and local race scenarios';$('badge').textContent=realReport?'LOCAL REPORT • OFFLINE':'HISTORICAL TEST • NO SCORES LOADED';$('view').innerHTML=historicalScreen();return}
 if(reviewing){stop();$('view').innerHTML=archiveView();return}
 if(tab>=17){$('view').innerHTML=[networkScreen,rlScreen,twinScreen][tab-17]();return}
 if(tab===7||tab===8){$('view').innerHTML=tab===7?deepView():strategyView();return}
 let html='';
 if(tab===0){
 let log=[];
 hist.slice().reverse().forEach((g,i)=>{let prev=F[g.lap-2];let events=[];
 if(!prev||g.flag!==prev.flag)events.push(g.flag);
 if(prev&&g.rain!==prev.rain)events.push(g.rain?'Rain starts':'Rain ends');
 const pits=C.filter((c,j)=>g.rows[j].pit);if(pits.length)events.push('Pit · '+pits.join(', '));
 if(prev){let leader=g.rows.findIndex(v=>v.rank===1);if(prev.rows[leader].rank!==1)events.push(C[leader]+' takes P1');let gain=prev.rows[a].rank-g.rows[a].rank;if(gain)events.push(C[a]+' '+(gain>0?'+':'')+gain+' places')}
 if(events.length)log.push('<div class="event"><b>L'+g.lap+'</b> &nbsp; '+events.join(' · ')+'</div>')});
 let r=rows[a],change=100*(r.win-(F[lap-2]?.rows[a].win??r.win));
 html=grid(card('Timing tower <small>· select any driver</small>',table('Pos|Car|Gap s|Last s|Tyre|Win|Pit L+1',order.map(j=>{let v=rows[j];return [v.rank,C[j]+(v.pit?' <b class="pit">P</b>':''),v.rank===1?'LEAD':'+'+fmt(v.gap),fmt(v.time),tyre(v),'<b class="win">'+pct(v.win)+'</b>',pct(v.next)]}),order)),
 card('Win probability · '+(lap===44?'final classification':'end of lap'),chart(pair(v=>v.win*100),0,100,44,'lap','%')+stats([['Focus',C[a]],['Rank','P'+r.rank],['Change · pp',(change>0?'+':'')+change.toFixed(1)],['Stops',r.stops]]))+
 card('Race log',log.slice(0,6).join('')+'<p>Position changes include pit cycles. They are not verified on-track passes.</p>')+card('Next-lap pit risk',chart(pair(v=>100*(v.next??0)).map(([n,y])=>[n,y.slice(0,43)]),0,100,43,'lap','%')))
 }else if(tab===1){
 const best=j=>Math.min(...hist.map(t=>t.rows[j].time));
 html=grid(card('Sector timing · seconds',table('Car|S1|S2|S3|Lap|Best',order.map(j=>[C[j],...rows[j].sectors.map(fmt),fmt(rows[j].time),fmt(best(j))]),order)),card('Lap time · s',chart(pair(v=>v.time),null,null,44))+[0,1,2].map(k=>card('Sector '+(k+1)+' · s',chart(pair(v=>v.sectors[k]),null,null,44))).join(''))
 }else if(tab===2){
 let stops=[];hist.forEach(g=>g.rows.forEach((r,j)=>{if(r.pit)stops.push([j,g.lap,r.service,r.tyre])}));stops.sort((x,y)=>x[2]-y[2]);
 const life={S:14,M:20,H:26,I:23},slope={S:.082,M:.048,H:.032,I:.052};
 const r=rows[a],compound=f.rain?'I':44-lap<=13?'S':r.tyre==='H'?'M':'H';
 let remaining=44-lap, loss=(f.flag==='GREEN'?18:10)+2.6;
 function plan(d){let t=d<remaining?loss:0;for(let i=1;i<=remaining;i++){let c=i<=d?r.tyre:compound,age=i<=d?r.age+i:i-d;t+=slope[c]*age+({S:-.58,M:-.25,H:.05,I:0})[c]+.11*Math.max(0,age-life[c])**2}return t}
 html=grid(card('Tyre history · nominal life',table('Car|Stints|Age|Laps left*|Next*|Pit L+1',order.map(j=>{let v=rows[j];return [C[j],hist.filter(t=>t.lap===1||t.rows[j].pit).map(t=>t.rows[j].tyre).join(' → '),v.age,Math.max(0,life[v.tyre]-v.age),remaining===0?'—':f.rain?'I':remaining<=13?'S':v.tyre==='H'?'M':'H',pct(v.next)]}),order)+'<p>* Fixed dry/wet rules for a possible next stop. Nominal useful life is a pace assumption. Physical safety and available sets are unknown.</p>'),
 card('Strategy sandbox · '+C[a],remaining?'<p>Stop now vs wait '+Math.min(delay,remaining)+' laps. Waiting until the finish skips the stop.</p><div class="row"><input id="delay" aria-label="Laps to wait" type="range" min="1" max="'+remaining+'" value="'+delay+'"></div>'+stats([['New tyre',compound],['Pit loss',loss.toFixed(1)+'s'],['Wait − now',(plan(Math.min(delay,remaining))-plan(0)).toFixed(2)+'s'],['To go',remaining]])+'<p>Positive favours stopping now. One change at most, constant conditions, no traffic, no rules check. Only the assumed wear and stop loss differ.</p>':'Race finished.')+
 card('Fastest stationary service · s',stops.length?table('Car|Team|Lap|Service|New',stops.slice(0,12).map(([j,l,s,t])=>[C[j],T[j>>1],l,fmt(s),t])):'No stops recorded.'))
 }else if(tab===3)html=sessionLab();
 else if(tab===4){
 function board(names,probs,team){const sum=(v,i)=>team?v[2*i]+v[2*i+1]:v[i];let ranks=names.map((_,i)=>i).sort((i,j)=>sum(f.projected,j)-sum(f.projected,i));return table('Pos|Name|Before|If finished now|Title',ranks.map((i,k)=>[k+1,names[i],sum(RACE.points,i),sum(f.projected,i),pct(probs[i])]))}
 html=grid(card('Drivers',board(C,f.wdc,false)),card('Constructors',board(T,f.wcc,true))+card('Title probability · simulated','<p>1,500 paths per lap. Four further races, fixed team pairs, full points and no sprints. Current winner sampled from the GRU, remaining places from noisy ranks. Future performance uses a separate fixed strength model. Random resolution of ties. Sorted by provisional points, with tied rows in roster order.</p>'+chart([a,b].map(j=>[C[j],hist.map(t=>100*t.wdc[j])]),0,100,44,'lap','%')))
 }else html=grid(card('Unseen simulated races',table('Model|Log loss ↓|Brier ↓|Top 1 ↑|Pit Brier ↓',Object.entries(R.metrics).map(([k,r])=>[k,fmt(r.log_loss),fmt(r.field_brier),pct(r.top1),fmt(r.pit_brier)]))+'<p>72 training, 14 calibration and 20 test races. Winner metrics average every pre-finish lap within each race and then average races. Baseline next-stop prediction uses the training pit rate. Uniform top-1 is expected random accuracy.</p>'),card('Read this before using the numbers','<p>The synthetic generator makes pace persistent and omits retirements. The model can learn these simplifications. It has never been tested on real F1 in this package.</p><p>Safety-car compression, rainfall, compound decisions and service times are scripted or sampled. Only end-of-lap snapshots are available. The final frame shows the result.</p>'))
 $('view').innerHTML=html
}
function stop(){clearInterval(timer);timer=null;$('play').textContent='▶ Play'}
function jump(k){lap=Math.max(1,Math.min(F.length,k));if(lap===F.length)stop();render()}
$('play').onclick=()=>{if(timer)return stop();if(lap===44)jump(1);$('play').textContent='Ⅱ Pause';timer=setInterval(()=>jump(lap+1),1250)};
$('seek').oninput=e=>{stop();jump(+e.target.value)};$('prev').onclick=()=>jump(lap-1);$('next').onclick=()=>jump(lap+1);
for(const id of ['a','b']){$(id).innerHTML=C.map((c,j)=>'<option value="'+j+'">'+c+'</option>').join('');$(id).onchange=e=>{if(id==='a')a=+e.target.value;else b=+e.target.value;render()}}
document.onclick=e=>{const t=e.target.closest('[data-car],[data-tab],[data-session]');if(!t)return;if(t.dataset.car!=null)a=+t.dataset.car;if(t.dataset.tab!=null)tab=+t.dataset.tab;if(t.dataset.session)session=t.dataset.session;render()};
document.onchange=e=>{if(e.target.id==='delay'){delay=+e.target.value;render()}};
a=F[15].rows.findIndex(r=>r.rank===1);b=F[15].rows.findIndex(r=>r.rank===2);render();
