'use strict';
// Short horizon timing model. Common conditions across every counterfactual stop.
function queueBox(arrival,service){
 let release=-Infinity;const wait=arrival.map(()=>0);
 arrival.map((t,j)=>j).sort((x,y)=>arrival[x]-arrival[y]).forEach(j=>{
    wait[j]=Math.max(0,release-arrival[j]);release=arrival[j]+wait[j]+service[j]
 });return wait
}
function stopPlans(f,i,j,draws=800){
 const r=f.rows[i],other=f.rows[j],mate=f.rows[i^1],n=Math.min(6,F.length-f.lap);
 if(!n||i===j)return null;
 const rain=lab.rain<0?(f.rain?.85:.15):lab.rain/100;
 const rnd=generator(f.lap*1237+14*i+j);
 const target=Math.min(2,n),strategies=[];
 for(let k=1;k<=n;k++)for(const compound of ['S','M','H','I'])strategies.push({k,compound,name:'L'+(f.lap+k)+' · '+compound,time:0,ahead:0,queue:0,traffic:0,delays:0});
 strategies.push({k:Infinity,name:'No stop',time:0,ahead:0,queue:0,traffic:0,delays:0});
 const drift={S:.082,M:.048,H:.032,I:.052},delta={S:-.58,M:-.25,H:.05,I:0},limit={S:14,M:20,H:26,I:23};
 for(let sample=0;sample<draws;sample++){
    const change=1+Math.floor(rnd()*Math.min(n,3)),willRain=rnd()<rain;
    const wet=Array.from({length:n},(_,k)=>k+1>=change?willRain:f.rain);
    const mainService=2.1+.8*rnd(),mateService=2.1+.8*rnd();
    const teammateLap=lab.stack===0?(j===(i^1)?target:Infinity):lab.stack===1?1:target;
    const mateDifference=mate.gap-r.gap+(rnd()-.5)*1.2;
    const wait=queueBox([0,mateDifference],[mainService,mateService]);
    const traffic=Array.from({length:n},()=>{
        const slot=rnd()*5;
        return Math.max(0,...Array.from({length:lab.congestion},()=>1.8-Math.abs(rnd()*7-slot)))
    });
    const paceNoise=(rnd()-.5)*.7*n;
    function cost(car,stop,tyre,service,queuing){
        let t=car.gap+n*car.pace;
        if(stop<=n)t+=(f.flag!=='GREEN'&&stop===1?10:18)+service+traffic[stop-1]+queuing+.45;
        const base=delta[car.tyre]+drift[car.tyre]*car.age;
        for(let k=1;k<=n;k++){
            const changed=k>=stop, c=changed?tyre:car.tyre,age=changed?k-stop+1:car.age+k;
            t+=delta[c]+drift[c]*age+.11*Math.max(0,age-limit[c])**2-base+(wet[k-1]!== (c==='I')?(wet[k-1]?6:3):0)
        }
        return t
    }
    const rivalLap=j===(i^1)?teammateLap:target;
    const rivalTyre=wet[rivalLap-1]?'I':'S';
    const rival=cost(other,rivalLap,rivalTyre,mateService,0);
    for(const plan of strategies){
        const stacking=plan.k===teammateLap&&plan.k!==Infinity;
        const q=stacking?wait[0]:0;
        const t=cost(r,plan.k,plan.compound,mainService,q)+paceNoise;
        plan.time+=t/draws;plan.queue+=q/draws;plan.delays+=+(q>0)/draws;
        plan.traffic+=(traffic[plan.k-1]||0)/draws;
        plan.ahead+=+(t<rival+(stacking&&j===(i^1)?wait[1]:0))/draws;
    }
 }
 strategies.sort((x,y)=>x.time-y.time);
 const rivalLap=j===(i^1)&&lab.stack===1?1:target;
 return {n,rain,rivalLap,strategies,early:strategies.find(p=>p.k<rivalLap),late:strategies.find(p=>p.k>rivalLap&&p.k<=n),same:strategies.find(p=>p.k===rivalLap)}
}
function planView(){
 const f=F[lap-1],d=stopPlans(f,a,b);
 if(!d)return card('Weather and strategy',lap===44?'Move to an earlier lap to simulate.':'Choose two distinct drivers.');
 const best=d.strategies[0];
 const controls=card('Weather and pit lane · '+C[a]+' vs '+C[b],'<div class="row">'+selector('rain','Rain by lap '+(lap+Math.min(d.n,3)),[[-1,'Scenario prior'],[0,'0%'],[25,'25%'],[50,'50%'],[75,'75%'],[100,'100%']])+selector('congestion','Other arrivals',[0,2,4,8,12].map(v=>[v,v]))+selector('stack','Teammate '+C[a^1],[[0,'Only if rival'],[1,'Pit next lap'],[2,'Pit second lap']])+'</div>'+
 '<p>Current condition '+(f.rain?'wet':'dry')+'. Rain scenario '+pct(d.rain)+'. Rival stops on L'+(lap+d.rivalLap)+'. '+d.n+'-lap horizon. Each plan uses the same 800 weather and traffic paths.</p>'+
 '<h3>Lowest expected elapsed time · '+best.name+'</h3><p>Probability of being ahead at the horizon '+pct(best.ahead)+'. Finishing the window without stopping may leave an obligation later.</p>');
 const row=(name,p)=>p?[name,p.name,(p.time-best.time).toFixed(2),pct(p.ahead)]:[name,'Unavailable','—','—'];
 const compare=card('Pit cycle · relative to the rival',table('Plan|Best stop|Loss s|Ahead',[row('Earlier',d.early),row('Together',d.same),row('Later',d.late),row('Extend',d.strategies.find(p=>!Number.isFinite(p.k)))])+
 '<p>Earlier and later stops test undercut and overcut timing. “Ahead” means ahead of the rival by elapsed time at the horizon. An actual pass or change of order is not guaranteed.</p>'+
 '<p>The box serves one car at a time. Arrival order, service time and the current teammate gap determine the queue. A separate merge delay represents pit-lane traffic.</p>');
 return grid(controls+compare,card('All candidates · seconds',table('Plan|Loss|Ahead|Queue risk|Wait|Merge',d.strategies.map(p=>[p.name,(p.time-best.time).toFixed(2),pct(p.ahead),pct(p.delays),p.queue.toFixed(2),p.traffic.toFixed(2)]))+
 '<small>Illustrative tyre costs. One change at most, a fixed rival stop, no inventory or compound-rule checks. Scenario rain is an input, not a forecast service.</small>'))
}
