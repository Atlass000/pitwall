'use strict';
// 3D world coordinates projected into an SVG. Camera axes are yaw and elevation.
// Vehicle units in metres. Circuit units are illustrative.
function projectMesh(yaw,tilt,scale,scene){
 const rad=Math.PI/180,cos=Math.cos,sin=Math.sin;
 const A=yaw*rad,B=tilt*rad;
 function camera([x,y,z]){
    const u=cos(A)*x-sin(A)*y,v=sin(A)*x+cos(A)*y;
    const depth=v*cos(B)+z*sin(B);
    const s=scale/(1-depth*scale/1750);
    return [460+u*s,257+s*(v*sin(B)-z*cos(B)),depth]
 }
 const draw=[];
 function face(vertices,fill,stroke='#101725',width=.6){
    const pts=vertices.map(camera);
    draw.push([avg(pts.map(p=>p[2])),'<polygon points="'+pts.map(p=>p[0].toFixed(2)+','+p[1].toFixed(2)).join(' ')+'" fill="'+fill+'" stroke="'+stroke+'" stroke-width="'+width+'"/>'])
 }
 function box(x,y,z,l,w,h,paint,top=paint){
    const bottom=[[-1,-1],[1,-1],[1,1],[-1,1]].map(([i,j])=>[x+i*l/2,y+j*w/2,z-h/2]);
    const roof=bottom.map(([i,j,k])=>[i,j,k+h]);
    for(let i=0;i<4;i++){let j=(i+1)%4;face([bottom[i],bottom[j],roof[j],roof[i]],i%2?'#304861':paint)}
    face(roof,top)
 }
 const overlay=scene(face,box,camera)||'';
 return '<svg viewBox="0 0 920 510" role="img" aria-label="Three dimensional '+lab.mode+' illustration" style="background:#091422;border-radius:9px">'+draw.sort((a,b)=>a[0]-b[0]).map(x=>x[1]).join('')+overlay+'</svg>'
}
function carMesh(face,box){
 const paint='#5e9ef7',bright='#b1d7ff',black='#1f2939',lime='#c2f76c';
 box(0,0,.09,3.98,1.45,.08,black,'#344152');
 box(.1,0,.28,2.48,1.28,.34,paint,'#28628c');
 box(.1,0,.5,1.6,.59,.33,paint,bright);
 box(-.28,0,.66,.7,.43,.11,black,'#121821');
 box(.57,0,.76,.75,.36,.32,paint,bright);
 box(.21,0,.99,.21,.29,.15,black,paint);
 box(-1.36,0,.32,1.55,.29,.22,paint,bright);
 box(-2.1,0,.23,.28,.23,.28,black);
 box(1.78,0,.42,.09,.19,.8,black);
 for(const x of [-1.5,1.49])for(const side of [-1,1]){
    const r=.36,y=side*.83,w=x<0?.30:.37;
    box(x,side*.46,.31,.11,.81,.06,'#8995ac');
    const ring=(k,radius)=>Array.from({length:24},(_,i)=>[x+radius*Math.cos(i*Math.PI/12),k,r+radius*Math.sin(i*Math.PI/12)]);
    const f=ring(y-w/2,r),b=ring(y+w/2,r);
    for(let k=0;k<24;k++){const j=(k+1)%24;face([f[k],f[j],b[j],b[k]],k<12?'#394457':'#151a26','#202939',.25)}
    for(const k of [-1,1]){
        const yc=y+k*w/2;
        face(ring(yc,r),'#171f2a','#596679');
        face(ring(yc+k*.002,.286),'#131b26','#f4c668',2);
        face(ring(yc+k*.006,.212),'#495b71');
        face(ring(yc+k*.009,.09),'#91a9c0');
    }
 }
 const flap=[[5,8],[13,17],[22,28]][lab.wing];
 for(const rear of [0,1]){
    const x=rear?1.59:-2.43,z=rear?.82:.14,w=rear?1.04:1.85;
    for(let m=0;m<2;m++){
        const angle=(m?flap[rear]:rear?5:3)*Math.PI/180,c=m?.17:.31,h=z+.063*m,start=x+.32*m;
        const point=(i,j)=>[start+c*i*Math.cos(angle),j*w/2,h+c*i*Math.sin(angle)];
        face([point(0,-1),point(0,1),point(1,1),point(1,-1)],m?lime:'#7aa9e9');
    }
    for(const k of [-1,1])box(x+.23,k*w/2,z+.055,.49,.025,.22,paint,bright);
 }
}
function trackMesh(face,box,cam){
 const p=t=>{
    const a=2*Math.PI*t,weight=[1,.5,1.22][lab.track];
    return [2.65*Math.cos(a)+.53*Math.cos(3*a+.6)*weight,1.86*Math.sin(a)+.38*Math.sin(4*a+.4),.22*Math.sin(3*a)+.085*Math.cos(6*a)]
 };
 const edge=(t,u)=>{
    const v=p(t),n=p(t+.0001),dx=n[0]-v[0],dy=n[1]-v[1],l=Math.hypot(dx,dy);
    return [v[0]-dy*u/l,v[1]+dx*u/l,v[2]]
 };
 for(let i=0;i<200;i++){
    const t=i/200,s=(i+1)/200;
    for(const [left,right,fill] of [[-.13,.13,'#44576a'],[-.16,-.13,i%2?'#d15b49':'#e1e6ea'],[.13,.16,i%2?'#d15b49':'#e1e6ea']])
        face([edge(t,left),edge(s,left),edge(s,right),edge(t,right)],fill,fill,.6)
 }
 let pins='';
 const f=F[lap-1];
 for(const j of [...C.keys()].sort((i,j)=>+(i===a||i===b)-+(j===a||j===b))){
    const r=f.rows[j],pos=edge(-r.gap/87,j%2?.048:-.048);
    const [x,y]=cam(pos),chosen=j===a||j===b,col=j===a?'#c2f76c':j===b?'#61d4ff':'#e5eaf0';
    pins+='<circle cx="'+x+'" cy="'+y+'" r="'+(chosen?7:3)+'" fill="'+col+'" stroke="#111"/>';
    if(chosen){
       const dy=j===a?-35:38;
       pins+='<path d="M'+x+' '+y+'v'+dy+'" stroke="'+col+'"/><text x="'+x+'" y="'+(y+dy+(j===a?-5:16))+'" fill="'+col+'" text-anchor="middle" font-size="17" stroke="#0a1526" stroke-width="3" paint-order="stroke">'+C[j]+' P'+r.rank+'</text>'
    }
 }
 return pins
}
function engineeringView(){
 const v=lab.speed/3.6,q=.5*1.2*v*v,area=1.5;
 const [cd,cl]=[[.23,.77],[.30,1.2],[.41,1.57]][lab.wing];
 const drag=q*area*cd,down=q*area*cl;
 // Re-run the reduced lap balance with a user-selected regeneration fraction.
 let E=2.4e6,speed=42,charged=0,assist=0,soc=[60];
 for(const [target,seconds] of [[84,8],[32,3],[62,6],[27,2.5],[76,9],[44,2],[85,9],[30,3],[59,5],[39,2],[79,8],[24,3],[60,6],[35,2],[78,9],[42,2.5]]){
    const k=Math.round(seconds*10),dv=(target-speed)/k;
    for(let i=0;i<k;i++){
        const u=speed+dv,m=.5*(speed+u);
        const demand=400*(u*u-speed*speed)+(.6*m*m+.015*800*9.81)*m*.1;
        const rec=Math.min(lab.harvest/100*Math.max(0,-demand),2e4,Math.max(0,.92*4e6-E)/.86);
        const motor=Math.min(.14*Math.max(0,demand),22000,Math.max(0,E-.12*4e6)*.91);
        E+=rec*.86-motor/.91;charged+=rec*.86;assist+=motor;speed=u;
    }
    soc.push(100*E/4e6)
 }
 const mesh=projectMesh(lab.angle,lab.tilt,lab.zoom*(lab.mode==='Track'?.94:1.33),lab.mode==='Track'?trackMesh:carMesh);
 const list=a=>a.map(x=>[x,x]);
 return grid(card('3D viewer · '+lab.mode,'<div class="row">'+selector('mode','View',list(['Track','Vehicle']))+selector('angle','Rotate',list([-90,-45,0,22,45,90,135,180]))+selector('tilt','Elevation',list([15,30,46,65,85]))+selector('zoom','Scale',list([70,85,100,110]))+'</div>'+mesh+
    (lab.mode==='Track'?circuitMenu()+'<p>Illustrative 3D layout. Pins approximate the time gap at a leader crossing using a constant 87-second lap. They are not GPS observations.</p>':'<p>Original low-poly concept car. Change wing configuration to rotate the front and rear flaps. For the separate wing CAD study use the engineering folder.</p>')),
    card('Wing scenario · illustrative coefficients','<div class="row">'+selector('wing','Setting',[[0,'Straight'],[1,'Balanced'],[2,'Corner']])+selector('speed','km/h',list([80,120,160,200,250,300,330]))+'</div>'+stats([['Drag N',Math.round(drag)],['Downforce N',Math.round(down)],['Drag kW',(drag*v/1000).toFixed(1)],['Down / drag',(cl/cd).toFixed(2)]])+'<p>ρ = 1.20 kg/m³ · S = 1.5 m² · CD = '+cd+' · Cdown = '+cl+'. Assumed values, no CFD solution.</p>')+
    card('Energy lab · independent 80 s cycle',selector('harvest','Braking share %',list([0,20,40,60,80,100]))+stats([['Stored MJ',(charged/1e6).toFixed(2)],['Assist MJ',(assist/1e6).toFixed(2)],['End SoC',pct(E/4e6)],['Min SoC',Math.min(...soc).toFixed(1)+'%']])+'<p>SoC sampled at segment boundaries. Fixed 14% deployment request and fixed road losses. These are independent educational parameters.</p>'))
}
