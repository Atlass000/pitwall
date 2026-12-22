"""Synthetic-only benchmark. Independent evaluation seeds 2000 through 2059."""
import json,csv
from pathlib import Path
import numpy as np
from simulate import race
from model import softmax
from v4_networks import WinnerNet,calibrate
from evaluate_deep import predict,bootstrap
from deep_models import pack,batch

OUT=Path(__file__).parent/'data'/'v4'

def measure(p,win):
    yy=np.eye(p.shape[2])[win][:,None,:]
    ll=-np.log(np.maximum((p*yy).sum(-1),1e-20))
    return dict(nll=float(ll.mean()),brier=float(((p-yy)**2).sum(-1).mean()),
                top1=float((p.argmax(-1)==win[:,None]).mean()),
                stages=[float(v.mean()) for v in np.array_split(ll,4,axis=1)]),ll.mean(1)

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    x,y,r,c=batch([pack(i) for i in range(86)])
    w=y.argmax(-1)
    seed_ids=list(range(2000,2060))
    test,yy,_,_=batch([pack(i) for i in seed_ids])
    demo=pack(900)[0][None]
    forecasts={};metrics={};losses={};params={}
    for kind,name in [('graph','Graph'),('transformer','Transformer')]:
        net=WinnerNet(kind)
        rng=np.random.default_rng(443)
        for epoch in range(20):
            curve=[]
            for idx in rng.permutation(72).reshape(-1,6):
                curve.append(net.update(x[idx],w[idx],.005 if epoch<15 else .0015))
            if epoch%5==4:print(kind,epoch+1,np.mean(curve),flush=True)
        val=net.forward(x[72:])[0]
        temp=calibrate(list(zip(val,w[72:])))
        net.save(OUT/(kind+'.npz'),temp)
        params[name]=dict(temperature=temp,weights=sum(a.size for a in net.w.values()))
        p=np.concatenate([softmax(net.forward(group)[0]/temp) for group in np.array_split(test,12)])
        metrics[name],losses[name]=measure(p,yy.argmax(-1))
        forecasts[name]=softmax(net.forward(demo)[0][0]/temp).round(8).tolist()
    scale=min(np.arange(.05,2.51,.05),key=lambda s:measure(softmax(-s*19*x[72:,...,0]),w[72:])[0]['nll'])
    # Only winner forecasts are used here. The other V2 priors are unused.
    prior=(scale,0.,np.zeros(5),np.zeros(4))
    chunks=[predict(z,prior) for z in np.array_split(test,10)]
    for name,val in predict(demo,prior).items():
        forecasts[name]=val[0][0].round(8).tolist()
        p=np.concatenate([v[name][0] for v in chunks])
        metrics[name],losses[name]=measure(p,yy.argmax(-1))
    paired={name:bootstrap(v-losses['GRU']) for name,v in losses.items() if name!='GRU'}
    report=dict(test_seeds=[2000,2059],simulated=True,scores=metrics,paired=paired,models=params)
    with (OUT/'race_scores.csv').open('w',newline='') as f:
        wr=csv.writer(f);wr.writerow(['seed',*losses]);wr.writerows(zip(seed_ids,*losses.values()))
    (OUT/'metrics.json').write_text(json.dumps(report,indent=2))
    (OUT/'models.js').write_text('const V4_MODELS='+json.dumps(dict(report=report,forecasts=forecasts),separators=(',',':'),allow_nan=False)+';')
    print(json.dumps(report,indent=2))
if __name__=='__main__':main()
