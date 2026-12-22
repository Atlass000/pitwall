// Logic smoke test using a minimal DOM substitute, no visual browser assertions.
const fs=require('node:fs'),vm=require('node:vm'),assert=require('node:assert/strict');
const elements={};
const document={getElementById(id){return elements[id]??={style:{},parentElement:{style:{}}}},addEventListener(){}};
let c=vm.createContext({document,setInterval,clearInterval});
const scripts=[...fs.readFileSync('Dashboard.html','utf8').matchAll(/<script src="([^"]+)"/g)].map(m=>m[1]);
for(const path of scripts)vm.runInContext(fs.readFileSync(path,'utf8'),c,{filename:path});
let count=0;
for(let t of [0,1,2,3,4,5,7,8,10,11,12,13,14,15,16,17,18,19])for(let k=1;k<=44;k++){
 vm.runInContext('tab='+t+';a='+k%20+';b='+(k+3)%20+';jump('+k+')',c);
 const html=elements.view.innerHTML;
 assert(html.includes('class="card"'));
 assert(!/NaN|undefined|Infinity/.test(html));count++;
}
console.log(count,'dashboard states rendered without non-finite values.');
vm.runInContext("tab=6;render()",c);
assert(elements.view.innerHTML.includes('archiveInput'));
vm.runInContext("archiveData={source:'OpenF1',title:'test',drivers:[{code:'AAA',laps:[[1,90,28,32,30]]},{code:'BBB',laps:[[1,91,29,32,30]]}],weather:[],control:[{message:'<img>'}]};render()",c);
assert(elements.view.innerHTML.includes('90.000')&&elements.view.innerHTML.includes('&lt;img&gt;'));
vm.runInContext("archiveData={source:'FastF1',title:'test',drivers:['AAA','BBB'].map(code=>({code,lap:4,seconds:90,channels:Object.fromEntries(['elapsed_s','gear','brake','speed_kmh','throttle_pct'].map(k=>[k,Array(501).fill(1)]))}))};render()",c);
assert(elements.view.innerHTML.includes('Elapsed delta'));
console.log('Archive empty, timing and telemetry views passed.')
vm.runInContext("tab=8;a=2;b=2;jump(14)",c);
assert(elements.view.innerHTML.includes('different rival'));
const same=vm.runInContext("scenario([.2,.1,.1,.1,.1],F[8].rows[1],F[8].rows[2],5,0,20.6,3,false,88,100)",c);
assert.equal(same.mean,0);assert.equal(same.ties,1);assert.equal(same.aheadNow,same.aheadLater);
const smoke="scenario([.2,.1,.1,.1,.1],F[8].rows[1],F[8].rows[2],5,2,20.6,3,false,88,100)";
assert.equal(JSON.stringify(vm.runInContext(smoke,c)),JSON.stringify(vm.runInContext(smoke,c)));
console.log('Rival choice, equal-action and paired simulation repeatability checks passed.');
for(let i=0;i<720;i++){
 vm.runInContext('tab=9;policyIndex='+i+';render()',c);
 assert(elements.view.innerHTML.includes('Scenario #')&&!/NaN|undefined|Infinity/.test(elements.view.innerHTML));
}
console.log('All 720 offline decision scenarios rendered.');
