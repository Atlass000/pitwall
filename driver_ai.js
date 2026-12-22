'use strict';
let importedFingerprints=null,fpError='',fpA=0,fpB=1;
function teammateStats(i,j,upto){
 const times=[],diff=[[],[],[]],stops=[[],[]];
 for(const f of F.slice(0,upto)){
    const x=f.rows[i],y=f.rows[j];
    [x,y].forEach((r,k)=>{if(r.pit)stops[k].push(r.service)});
    if(f.flag!=='GREEN'||x.pit||y.pit||x.age<2||y.age<2)continue;
    times.push(x.time-y.time);diff.forEach((s,k)=>s.push(x.sectors[k]-y.sectors[k]))
 }
 return {times,diff,stops}
}
function fingerprintsView(){
 const mate=a^1,head=teammateStats(a,mate,lap);
 const show=x=>x.length?fmt(avg(x)):'—';
 const report=card('Teammate comparison · '+T[a>>1],'<p>'+C[a]+' minus '+C[mate]+' through L'+lap+'. Negative means the focus car is faster. Green laps only, excluding stops and the first lap of a set.</p>'+
 table('Matched laps|Lap Δ s|S1 Δ|S2 Δ|S3 Δ',[[head.times.length,show(head.times),...head.diff.map(show)]])+
 table('Driver|Stops|Mean service s|Current tyre',[a,mate].map((j,k)=>[C[j],head.stops[k].length,show(head.stops[k]),tyre(F[lap-1].rows[j])]))+
 '<p>Tyre ages, traffic and fuel may differ. Times describe the paired laps and cannot isolate driving skill.</p>');
 const d=importedFingerprints||FINGERPRINT_DATA,local=!!importedFingerprints;
 const i=local?fpA:a,j=local?fpB:b;
 function sim(i,j){
    const x=d.embedding[i],y=d.embedding[j];
    return sum(x.map((v,k)=>v*y[k]))/Math.max(1e-12,Math.sqrt(sum(x.map(v=>v*v))*sum(y.map(v=>v*v))))
 }
 const pick=(id,k)=>'<select id="'+id+'" aria-label="'+id+'">'+d.labels.map((n,z)=>'<option value="'+z+'" '+(z===k?'selected':'')+'>'+esc(n)+'</option>').join('')+'</select>';
 const ranked=d.labels.map((v,k)=>[esc(v),sim(i,k),k]).filter(r=>r[2]!==i).sort((x,y)=>y[1]-x[1]);
 const box=card('Masked telemetry encoder · '+(local?'local import':'synthetic reference laps'),'<div class="row"><input type="file" id="fpFile" aria-label="Import fingerprints" accept=".json">'+(local?'<button id="fpReset">Reset</button>':'')+'</div><p class="pit">'+esc(fpError)+'</p>'+
    (local?pick('fpA',i)+pick('fpB',j):'<p>Select focus and rival above. These are generated reference laps independent of the race replay.</p>')+
    '<h3>Cosine similarity · '+sim(i,j).toFixed(5)+'</h3>'+
    table('Code|Max km/h|Full gas|Brake|Shifts',[i,j].map(k=>[esc(d.labels[k]),d.stats[k][0].toFixed(1),pct(d.stats[k][1]),pct(d.stats[k][2]),d.stats[k][3]]))+
    '<p>Similarity uses 24 learned features. A large value may reflect a shared circuit or car. Import comparison.json from fingerprints.py to inspect local lap features.</p>'+
    table('Closest to '+esc(d.labels[i])+'|Similarity',ranked.slice(0,5).map(r=>[r[0],r[1].toFixed(6)])));
 const metrics=card('Reconstruction error · held-out laps','<p>Training '+d.metrics.train_laps+' laps · test '+d.metrics.holdout_laps+' laps. Lower root mean square error is better.</p>'+table('Channel|Encoder|Interpolation',FINGERPRINT_DATA.channels.map((v,k)=>[v,fmt(d.metrics.rmse[k]),fmt(d.metrics.linear_rmse[k])]))+
 '<small>The encoder reconstructs masked signals. It was not trained to identify a driver. It does not feed the race model.</small>');
 return grid(report+metrics,box)
}
function validateFP(d){
 const vec=(x,n)=>Array.isArray(x)&&x.length===n&&x.every(Number.isFinite);
 if(d.simulated!==false||!Array.isArray(d.labels)||d.labels.length<2||d.labels.length>300||!d.labels.every((x,j)=>typeof x==='string'&&x.length<=60&&vec(d.embedding[j],24)&&vec(d.stats[j],4))||
 !vec(d.metrics.rmse,4)||!vec(d.metrics.linear_rmse,4)||!Number.isInteger(d.metrics.train_laps)||!Number.isInteger(d.metrics.holdout_laps))throw Error('Invalid local comparison. Supply two or more test laps.')
 return d
}
document.addEventListener('change',async e=>{
 const id=e.target.id;
 if(id==='fpFile'&&e.target.files.length){
    try{if(e.target.files[0].size>2000000)throw Error('2 MB limit');importedFingerprints=validateFP(JSON.parse(await e.target.files[0].text()));fpA=0;fpB=1;fpError=''}
    catch(err){fpError=err.message}
 }else if(id==='fpA')fpA=+e.target.value;
 else if(id==='fpB')fpB=+e.target.value;
 else return;
 render()
});
document.addEventListener('click',e=>{if(e.target.id==='fpReset'){importedFingerprints=null;fpError='';render()}});
