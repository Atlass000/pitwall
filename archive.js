// Local-only review. Escape all provider text before writing to the page.
let archiveData=null, archiveLeft=0,archiveRight=1,archiveError='';
const esc=v=>String(v??'—').replace(/[&<>"']/g,c=>({'&':'&amp;','<':'&lt;','>':'&gt;','"':'&quot;',"'":'&#39;'}[c]));
function archiveView(){
 let head=card('Review a downloaded session','<p>Choose archive.json produced by export_archive.py. The file stays in your browser. This is an after-session report. Source data may be incomplete or revised. No simulated win predictions apply here.</p><input id="archiveInput" type="file" accept=".json"><p class="pit">'+esc(archiveError)+'</p>');
 if(!archiveData)return head;
 let data=archiveData,all=data.drivers;
 const pick=(key,i)=>'<select aria-label="Archive driver '+key+'" id="archive'+key+'">'+all.map((v,j)=>'<option value="'+j+'" '+(j===i?'selected':'')+'>'+esc(v.code)+'</option>').join('')+'</select>';
 const pair=[all[archiveLeft],all[archiveRight]];
 head+='<div class="row" style="margin:15px 0"><strong>'+esc(data.source)+' · '+esc(data.title)+'</strong>'+pick('Left',archiveLeft)+pick('Right',archiveRight)+'</div>';
 if(data.source==='FastF1'){
  const curve=(key,title)=>card(title,chart(pair.map(d=>[esc(d.code),d.channels[key]]),null,null,501,'distance'));
  return head+grid(card('Best eligible lap',table('Driver|Lap|Time s',all.map(v=>[esc(v.code),v.lap,fmt(v.seconds)])))+curve('speed_kmh','Speed · km/h')+curve('gear','Gear'),curve('throttle_pct','Throttle · %')+curve('brake','Brake switch')+card('Elapsed delta · s',chart([['Left minus right',pair[0].channels.elapsed_s.map((n,i)=>n-pair[1].channels.elapsed_s[i])]],null,null,501,'distance')))
 }
 const laps=v=>card(esc(v.code)+' · recorded timing (s)',table('Lap|Time|S1|S2|S3',v.laps.map(row=>row.map((n,i)=>n==null?'—':i===0?n:fmt(n)))));
 const notices=card('Control · provider messages',data.control.map(e=>'<div class="event">'+esc(e.date)+' · '+esc(e.scope)+' · '+esc(e.flag)+'<br>'+esc(e.message)+'</div>').join('')||'No records');
 const weather=card('Weather · provider samples',table('UTC / offset|Air °C|Track °C|Rain',data.weather.map(e=>[e.date,e.air_temperature,e.track_temperature,e.rainfall].map(esc))));
 return head+grid(laps(pair[0]),laps(pair[1]))+'<br>'+grid(notices,weather)
}
document.addEventListener('change',async e=>{
 const id=e.target.id;
 if(id==='archiveInput'&&e.target.files.length){
  try{
   const file=e.target.files[0];if(file.size>8000000)throw Error('8 MB limit.');
   const d=JSON.parse(JSON.stringify(JSON.parse(await file.text())).replace(/\\"|[<>&'`]/g,''))/* no markup from imported files, in names or values */;
   if(d.version!==1||!['OpenF1','FastF1'].includes(d.source)||!Array.isArray(d.drivers)||!d.drivers.length||d.drivers.length>60)throw Error('Use the archive export format.');
   for(let v of d.drivers){
    if(typeof v.code!=='string'||v.code.length>30)throw Error('Driver code invalid');
    if(d.source==='OpenF1'){
     if(!Array.isArray(v.laps)||v.laps.length>1000||!v.laps.every(r=>Array.isArray(r)&&r.length===5&&r.every(n=>n===null||Number.isFinite(n))))throw Error('Lap format invalid');
     for(const k of ['control','weather'])if(!Array.isArray(d[k])||!d[k].every(o=>o&&typeof o==='object'))throw Error('Missing event table')
    }else{
     if(!Number.isFinite(v.lap)||!Number.isFinite(v.seconds))throw Error('Invalid lap time');
     for(let k of ['speed_kmh','throttle_pct','gear','brake','elapsed_s'])if(!Array.isArray(v.channels[k])||v.channels[k].length!==501||!v.channels[k].every(Number.isFinite))throw Error('Expected 501 samples per channel')
    }
   }
   archiveData=d;archiveLeft=0;archiveRight=Math.min(1,d.drivers.length-1);archiveError=''
  }catch(err){archiveData=null;archiveError=err.message}
  render()
 }else if(id==='archiveLeft'||id==='archiveRight'){
  if(id==='archiveLeft')archiveLeft=+e.target.value;else archiveRight=+e.target.value;render()
 }
});
