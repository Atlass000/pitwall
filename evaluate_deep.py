"""New synthetic benchmark. Never optimizer input. Run after train_deep.py."""
from pathlib import Path
import csv,json
import numpy as np
from model import FieldGRU,softmax
from deep_models import TemporalNet,pack,batch,stop_distribution,H
from train_deep import ROOT

def win_nll(p,y):
    return -np.log(np.maximum((p*y[:,None,:]).sum(-1),1e-18))

def bootstrap(d):
    rng=np.random.default_rng(92)
    draws=rng.choice(d,(4000,len(d)),replace=True).mean(1)
    return dict(mean=float(d.mean()),lower=float(np.quantile(draws,.025)),
                upper=float(np.quantile(draws,.975)),better_races=int((d<0).sum()))

def summary(p,pit,first,compound,y,risk,tyre):
    loss=win_nll(p,y)
    hit=p.argmax(-1)==y.argmax(-1)[:,None]
    conf=p.max(-1)
    out=dict(log_loss=loss.mean(),top1=hit.mean(),
             field_brier=np.sum((p-y[:,None,:])**2,axis=-1).mean(),
             pit1_brier=np.mean((pit-risk[...,0])**2))
    if first is not None:
        # Only cuts with a full five laps to go, including stops exactly on the last lap.
        prob=first[:,:1-H].sum(-1)
        actual=np.nansum(risk[:,:1-H],axis=-1)>0
        out['pit5_brier']=np.mean((prob-actual)**2)
        out['pit5_rate']=np.mean(actual)
    if compound is not None:
        known=(tyre>=0)
        known[:,1-H:]=False
        out['compound_accuracy']=np.mean(compound[known].argmax(-1)==tyre[known])
        out['compound_log_loss']=-np.mean(np.log(np.maximum(compound[known][np.arange(known.sum()),tyre[known]],1e-18)))
    by_phase=[float(a.mean()) for a in np.array_split(loss,4,axis=1)]
    bins=[]
    for lo in range(0,100,10):
        m=(conf>=lo/100)&(conf<((lo+10)/100) if lo<90 else conf<=1)
        if m.any():bins.append(dict(low=lo,n=int(m.sum()),expected=float(conf[m].mean()),observed=float(hit[m].mean())))
    return dict(metrics={k:float(v) for k,v in out.items()},quarters=by_phase,calibration=bins),loss.mean(axis=1)

def predict(x,training):
    lam,base1,base5,baseC=training
    with np.load(ROOT.parent/'demo_weights.npz',allow_pickle=False) as z:
        net=FieldGRU()
        net.w={k:z[k] for k in net.w}
        gp,gq=np.stack([np.stack(net.predict(v,float(z['temperature']))) for v in x],axis=1)
    result={}
    rp=softmax(-lam*x[...,0]*(x.shape[2]-1))
    result['Rank']=(rp,np.full_like(rp,base1),np.broadcast_to(base5,(*rp.shape,H)),np.broadcast_to(baseC,(*rp.shape,4)))
    result['GRU']=(gp,gq,None,None)
    for name,label in [('tcn','TCN'),('attention','Attention')]:
        model,t=TemporalNet.load(ROOT/(name+'.npz'))
        p,q,c=model.predict(x,t)
        masses,_=stop_distribution(q,np.arange(x.shape[1],0,-1)[None,:,None])
        result[label]=(p,q[...,0],masses,c)
    result['Blend']=(np.mean([result[n][0] for n in ('GRU','TCN','Attention')],axis=0),
                     np.mean([result[n][1] for n in ('GRU','TCN','Attention')],axis=0),None,None)
    return result

def main():
    x,w,r,c=batch([pack(i) for i in range(86)])
    lam=min(np.arange(.05,2.51,.05),key=lambda k:win_nll(softmax(-k*x[72:,...,0]*(x.shape[2]-1)),w[72:]).mean())
    base1=r[:72,...,0].mean()
    base5=(r[:72,:1-H]==1).mean(axis=(0,1,2))
    mask=c[:72,:1-H]>=0
    baseC=np.bincount(c[:72,:1-H][mask],minlength=4)/mask.sum()
    prior=(lam,base1,base5,baseC)
    seeds=list(range(1200,1260))
    x,y,risk,tyre=batch([pack(i) for i in seeds])
    # Bound memory on laptops by predicting in blocks.
    groups=[predict(z,prior) for z in np.array_split(x,10)]
    metrics={}; per_race={}
    for name in groups[0]:
        vals=[None if a[0] is None else np.concatenate(a) for a in zip(*(g[name] for g in groups))]
        metrics[name],per_race[name]=summary(*vals,y,risk,tyre)
    diffs={name:bootstrap(v-per_race['GRU']) for name,v in per_race.items() if name!='GRU'}
    report=dict(simulated=True,test_races=len(seeds),test_seed_range=[seeds[0],seeds[-1]],
        rank_slope=float(lam),metrics=metrics,delta_vs_gru=diffs)
    (ROOT/'benchmark.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    with (ROOT/'test_races.csv').open('w',newline='') as f:
        writer=csv.writer(f);writer.writerow(['simulation_seed',*per_race])
        writer.writerows(zip(seeds,*per_race.values()))
    demo_x=pack(900)[0][None]
    out={}
    for name,(p,q,m,c) in predict(demo_x,prior).items():
        out[name]=dict(win=p[0].round(8).tolist(),pit=q[0].round(8).tolist())
        if name in ['TCN','Attention']:
            out[name].update(first=m[0].round(8).tolist(),compound=c[0].round(8).tolist())
    (ROOT/'experiments.js').write_text('const EXPERIMENTS='+json.dumps(dict(report=report,race=out),separators=(',',':'),allow_nan=False)+';')
    for name,v in metrics.items():print(name,v['metrics'])
    print('Paired intervals',diffs)
if __name__=='__main__':main()
