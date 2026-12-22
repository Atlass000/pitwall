"""Fit on synthetic races 0:72 and pick winner temperatures on 72:86 only."""
from pathlib import Path
import json
import numpy as np
from deep_models import batch,pack,TemporalNet,softmax

ROOT=Path(__file__).resolve().parent/'data'/'deep'
def main():
    ROOT.mkdir(exist_ok=True)
    x,w,r,c=batch([pack(i) for i in range(86)])
    for name,enabled in [('tcn',False),('attention',True)]:
        net=TemporalNet(enabled)
        rng=np.random.default_rng(487)
        curve=[]
        for epoch in range(24):
            losses=[]
            for idx in rng.permutation(72).reshape(-1,6):
                losses.append(net.update(x[idx],w[idx],r[idx],c[idx],lr=.005 if epoch<17 else .0015))
            logits=net.forward(x[72:])[0][...,0]
            def score(t):
                return float(-np.log(np.maximum((softmax(logits/t)*w[72:,None,:]).sum(-1),1e-18)).mean())
            curve.append(dict(epoch=epoch+1,training_objective=float(np.mean(losses)),validation_nll=score(1.)))
            if epoch%4==3:print(name,curve[-1],flush=True)
        temp=float(min(np.arange(.50,2.51,.05),key=score))
        net.save(ROOT/(name+'.npz'),temp)
        out=dict(name=name,parameters=sum(a.size for a in net.w.values()),temperature=temp,validation_log_loss=score(temp),curve=curve)
        (ROOT/(name+'_training.json')).write_text(json.dumps(out,indent=2))
        print(name,'saved',temp,score(temp),flush=True)
if __name__=='__main__':main()
