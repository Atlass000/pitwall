'use strict';
function networkScreen(){
 const {report,forecasts}=V4_MODELS,idx=Math.min(42,lap-1);
 const paths=['GRU','Graph','Transformer','Blend'].map(m=>[m,forecasts[m].slice(0,idx+1).map(r=>100*r[a])]);
 const order=C.map((c,i)=>i).sort((i,j)=>F[idx].rows[i].rank-F[idx].rows[j].rank);
 const left=card('GNN and Transformer · '+C[a],chart(paths,0,100,43,'lap','%')+
 '<p>'+ (lap===44?'L43 was the last decision. ':'')+'Graph exchanges messages with the car ahead and behind over two steps. Transformer attends to earlier and current laps of each car. Blend is the original GRU / TCN / Attention average.</p>')+
 card('Same 60 unseen simulations',table('Model|Loss ↓|Brier ↓|Top 1|GPs vs GRU',Object.entries(report.scores).sort((a,b)=>a[1].nll-b[1].nll).map(([n,s])=>[n,fmt(s.nll),fmt(s.brier),pct(s.top1),n==='GRU'?'—':report.paired[n].better_races+'/60']))+
 '<p>Top 1 is the fraction of pre-finish snapshots with the eventual winner ranked first. GPs vs GRU counts races with lower average log loss. Different seeds from Model check and Deep learning.</p>');
 const right=card('Field at L'+(idx+1),table('Car|GRU|Graph|Transformer|Blend',order.map(j=>[C[j],...['GRU','Graph','Transformer','Blend'].map(n=>pct(forecasts[n][idx][j]))]),order))+
 card('Uncertainty · paired whole-race bootstrap',table('Loss vs GRU|Mean|Low|High',['Graph','Transformer'].map(k=>[k,...['mean','lower','upper'].map(s=>fmt(report.paired[k][s]))]))+'<p>Negative favours the challenger. These intervals measure variation in the simulated test races only.</p>');
 return grid(left,right)
}
let realReport=null,realFrames=null,realCut=0,realCar=0,realErr='',realPolicy='Rule';
function checkReport(d){
 const valid=x=>Number.isFinite(x)&&x>=0&&x<=1000;
 if(d.schema!=='pitwall-historical-1'||d.source!=='FastF1'||!Array.isArray(d.manifest)||d.manifest.length>400||![0,1,2].every(k=>d.manifest.some(r=>r.split===k)))throw Error('Use a FastF1 backtest report with three splits.');
 if(!d.manifest.every(r=>Number.isInteger(r.year)&&Number.isInteger(r.round)&&valid(r.coverage)&&r.coverage<=1&&[0,1,2].includes(r.split)))throw Error('Invalid event list');
 for(const name of ['Rank','GRU','TCN','Attention','Blend','Graph','Transformer']){
    const v=d.metrics[name];if(![v.nll,v.top1,v.brier].every(valid)||v.top1>1)throw Error('Invalid metrics')
 }
 if(d.metrics.RankGridGap && !['nll','top1','brier'].every(k=>valid(d.metrics.RankGridGap[k])))throw Error('Invalid comparator');
 return d
}
function checkAnchors(d){
 if(d.schema!=='pitwall-anchors-1'||d.source!=='FastF1'||!Array.isArray(d.frames)||!d.frames.length||d.frames.length>150)throw Error('Choose a FastF1 .anchors.json file');
 for(const f of d.frames){
    if(!Number.isInteger(f.lap)||!Number.isInteger(f.finish)||f.lap<1||f.finish<=f.lap||f.finish-f.lap>44||f.finish>150||!Array.isArray(f.rows)||f.rows.length<2||f.rows.length>36||typeof f.rain!=='boolean'||!Array.isArray(f.omitted))throw Error('Invalid race cut');
    if(!f.rows.every((r,i)=>typeof r.code==='string'&&/^[A-Z0-9]{2,5}$/.test(r.code)&&typeof r.team==='string'&&r.rank===i+1&&['S','M','H','I'].includes(r.tyre)&&[r.gap,r.pace,r.stops,r.age].every(v=>Number.isFinite(v)&&Math.abs(v)<300))||new Set(f.rows.map(v=>v.code)).size!==f.rows.length)throw Error('Invalid driver state')
 }
 return d
}
document.addEventListener('change',async e=>{
 const id=e.target.id;
 if(id==='realCut'){realCut=+e.target.value;realCar=0}
 else if(id==='realCar')realCar=+e.target.value;
 else if(id==='realPolicy')realPolicy=e.target.value;
 else if((id==='realReport'||id==='realFrames')&&e.target.files.length){
    try{
        const file=e.target.files[0];if(file.size>5000000)throw Error('5 MB limit');
        const d=JSON.parse(JSON.stringify(JSON.parse(await file.text())).replace(/\\"|[<>&'`]/g,''))/* no markup from imported files, in names or values */;
        if(id==='realReport')realReport=checkReport(d);
        else{realFrames=checkAnchors(d);realCut=0;realCar=0}
        realErr=''
    }catch(err){realErr=err.message}
 }else return;
 render()
});
function historicalScreen(){
 const top=card('Historical backtest · local only','<p>Run START-VALIDATION.cmd and choose 2 for the 38-race study or 3 for separate 2025 and 2026 evaluations. Open a report.json below for measured scores. Option 4 retrieves standings only. Files stay on this computer.</p>'+
 '<div class="row"><label>Report <input type="file" id="realReport" accept=".json"></label><label>Race state <input type="file" id="realFrames" accept=".json"></label></div><p class="pit">'+esc(realErr)+'</p>');
 const d=realReport;
 const score=d?card('Imported evaluation · '+esc(d.run)+' / Test '+[...new Set(d.manifest.filter(r=>r.split===2).map(r=>r.year))].join(', '),stats([['Train',d.manifest.filter(r=>r.split===0).length],['Validation',d.manifest.filter(r=>r.split===1).length],['Test',d.manifest.filter(r=>r.split===2).length],['Coverage',pct(avg(d.manifest.map(r=>r.coverage)))]])+
    table('Model|Loss ↓|Brier ↓|Top 1',['Rank','RankGridGap','GRU','TCN','Attention','Blend','Graph','Transformer'].filter(n=>d.metrics[n]).map(n=>[n,fmt(d.metrics[n].nll),fmt(d.metrics[n].brier),pct(d.metrics[n].top1)]))+
    '<p>Imported, reconstructed archive. Confirm source and coverage before interpretation. A short plan is only a workflow test.</p>'):
    card('Real-race accuracy · unverified','<p>The bundled ML scores come from simulations. No historical telemetry was downloaded for this release. The evaluation plan shows which races to retrieve. Browser checks cover dashboard behavior only.</p>');
 let branch=card('Historical scenario','<p>Choose an exported .anchors.json race file. The model will estimate your selected car’s remaining race under the fixed rule and the learned pit policy. Results are counterfactual simulations.</p>');
 if(realFrames){
    const state=realFrames.frames[realCut],car=state.rows[realCar];
    const opt={...v4,weather:'Hold',caution:'None',retire:'Off',wear:100,setup:'Balanced',energy:70,seed:7};
    const results=['Rule','DDQN'].map(policy=>runTwin(opt,realCar,policy,state).at(-1).rows[realCar]);
    const opts=(id,list,k)=>'<select id="'+id+'" aria-label="'+id+'">'+list.map((u,i)=>'<option value="'+i+'" '+(i===k?'selected':'')+'>'+esc(u)+'</option>').join('')+'</select>';
    branch=card(esc(realFrames.title)+' · simulated finish','<div class="row">'+opts('realCut',realFrames.frames.map(f=>'L'+f.lap),realCut)+opts('realCar',state.rows.map(r=>r.code),realCar)+'</div>'+
      '<p>Start P'+car.rank+' on '+car.tyre+' · '+state.rows.length+' modeled cars · '+state.omitted.length+' omitted · '+(state.finish-state.lap)+' laps left.</p>'+
      table('Policy|Finish|Total stops|Time vs rule s',results.map((v,k)=>[k?'DDQN':'Rule','P'+v.rank,v.stops,fmt(v.elapsed-results[0].elapsed)]))+
      '<p>The imported cut supplies approximate gaps and last recorded tyres. Future weather stays fixed, no new caution or retirement is simulated, and energy and fuel are estimated. Only the included cars count. This scenario is separate from the backtest.</p>')
 }
 const planRows=[[2022,'Training',0,[1,2,3,4,5,6,8,9,11,12,13,14,15,16,19,20,21,22]],
                 [2023,'Calibration',1,[1,2,4,5,6,7,8,9]],
                 [2024,'Test',2,[1,2,3,4,5,6,8,9,10,11,12,13]]];
 const planCard=card('38-race evaluation plan',table('Season|Purpose|Planned|In report',planRows.map(([y,label,k,rounds])=>[
    y,label,rounds.length,d?rounds.filter(rd=>d.manifest.some(r=>r.year===y&&r.round===rd&&r.split===k)).length:'-'
 ]))+'<p>Counts match the selected local report by season, round and purpose. The 2025 and 2026 tests use the same earlier training and calibration races.</p>'+
 '<details><summary>View planned rounds</summary>'+planRows.map(([y,label,k,rounds])=>'<p><b>'+y+'</b> &nbsp; '+rounds.join(', ')+'</p>').join('')+'</details>');
 return grid(top+score,planCard+branch)
}
