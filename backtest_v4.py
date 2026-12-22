"""Train from scratch on collected weekends and create a local, inspectable report."""
import argparse,json,hashlib
from pathlib import Path
import numpy as np
from real_weekends import ROOT,SCHEMA,plan,build,digest
from model import FieldGRU,softmax
from deep_models import TemporalNet
from v4_networks import WinnerNet,calibrate
from evaluate_deep import bootstrap

def train_one(key,sets,epochs,folder,seed=12):
    size=sets[0][0]['x'].shape[-1]
    if key=='GRU':net=FieldGRU(seed=seed,n_features=size)
    elif key in ['TCN','Attention']:net=TemporalNet(key=='Attention',seed=seed,n_features=size)
    else:net=WinnerNet(key.lower(),size,seed=seed)
    rng=np.random.default_rng(seed)
    for epoch in range(epochs):
        for j in rng.permutation(len(sets[0])):
            d=sets[0][j];x=d['x'];winner=d['win']
            if key=='GRU':net.update(x,winner,d['haz'][...,0])
            elif key in ['TCN','Attention']:
                net.update(x[None],np.eye(x.shape[1])[winner][None],d['haz'][None],d['tyre'][None])
            else:net.update(x[None],np.array([winner]))
    def logits(d):
        x=d['x']
        if key=='GRU':return net.forward(x)[0][...,0]
        if key in ['TCN','Attention']:return net.forward(x[None])[0][0,...,0]
        return net.forward(x[None])[0][0]
    temp=calibrate([(logits(d),d['win']) for d in sets[1]])
    file=folder/(key+'.npz')
    if key=='GRU':np.savez_compressed(file,temperature=temp,**net.w)
    else:net.save(file,temp)
    return [softmax(logits(d)/temp) for d in sets[2]],temp

def summarize(pred,hold):
    losses=[];brier=[];hits=[];stage=[]
    for p,d in zip(pred,hold):
        j=d['win']
        if not np.isfinite(p).all() or not np.allclose(p.sum(-1),1):raise ValueError('Broken probability')
        loss=-np.log(np.maximum(1e-20,p[:,j]))
        losses.append(float(loss.mean()))
        brier.append(float(((p-np.eye(p.shape[1])[j])**2).sum(-1).mean()))
        hits.append(float((p.argmax(-1)==j).mean()))
        stage.append([float(s.mean()) for s in np.array_split(loss,4)])
    return dict(nll=float(np.mean(losses)),brier=float(np.mean(brier)),top1=float(np.mean(hits)),
                stages=np.mean(stage,0).tolist(),by_race=losses)

def simple_score(d,params):
    # A transparent comparator. Penalties are per position, per scaled gap and per grid slot.
    pos,gap,grid=params
    x=d['x'];n=x.shape[1]
    return softmax(-pos*(n-1)*x[...,0]-gap*x[...,1]-grid*(n-1)*x[...,12])

def compare(sets,epochs,folder):
    if any(not s for s in sets):raise ValueError('Need three nonempty splits')
    folder.mkdir(parents=True,exist_ok=True)
    def rank(d,s):return softmax(-s*d['x'][...,0]*(d['x'].shape[1]-1))
    lam=float(min(np.arange(.05,2.51,.05),key=lambda s:summarize([rank(d,s) for d in sets[1]],sets[1])['nll']))
    predictions={'Rank':[rank(d,lam) for d in sets[2]]}
    settings={'rank_slope':lam}
    candidates=[(p,g,b) for p in (.15,.40,.70,1.) for g in (0.,1.,3.) for b in (0.,.1,.3)]
    def score(par):
        return np.mean([-np.log(np.maximum(1e-20,simple_score(d,par)[:,d['win']])).mean() for d in sets[1]])
    setting=min(candidates,key=score)
    settings['RankGridGap']=setting
    predictions['RankGridGap']=[simple_score(d,setting) for d in sets[2]]
    for key in ['GRU','TCN','Attention','Graph','Transformer']:
        print('Training',key,flush=True)
        predictions[key],settings[key]=train_one(key,sets,epochs,folder)
    predictions['Blend']=[np.mean(p,axis=0) for p in zip(*(predictions[k] for k in ['GRU','TCN','Attention']))]
    metrics={key:summarize(v,sets[2]) for key,v in predictions.items()}
    for k,v in metrics.items():
        v['vs_rank']=bootstrap(np.array(v['by_race'])-np.array(metrics['Rank']['by_race']))
        v['vs_simple']=bootstrap(np.array(v['by_race'])-np.array(metrics['RankGridGap']['by_race']))
    forecasts=[dict(codes=d['codes'],cut_s=d['cuts'],winner=d['codes'][d['win']],
                    predictions={key:p[i].round(8).tolist() for key,p in predictions.items()}) for i,d in enumerate(sets[2])]
    return metrics,settings,forecasts

def backtest(path,epochs,folder=ROOT,smoke=False):
    events=plan(path);manifest=[];sets=[[],[],[]]
    for y,rd,laps,k in events:
        file=folder/f'{y}_{rd:02}.json'
        if not file.exists():raise FileNotFoundError(f'Collect {file} first. No simulation fallback.')
        event=json.loads(file.read_text(encoding='utf8'))
        if (event['year'],event['round'],event['scheduled'])!=(y,rd,laps):raise ValueError('Event/plan mismatch')
        if event.get('origin')!=('fixture' if smoke else 'FastF1'):raise ValueError('Wrong event source')
        d=build(event)
        coverage=float(1-d['x'][...,18].mean())
        if coverage<.5:raise ValueError('Less than 50% telemetry coverage. Audit extraction before scoring.')
        sets[k].append(d)
        manifest.append(dict(year=y,round=rd,split=k,digest=digest(file),coverage=coverage,cuts=len(d['cuts']),
                             title=event['title'],version=event['version']))
    src=Path(__file__).resolve().parent
    code={f:digest(src/f) for f in ['real_weekends.py','backtest_v4.py','model.py','deep_models.py','v4_networks.py','evaluate_deep.py']}
    run=hashlib.sha256(json.dumps([manifest,epochs,SCHEMA,code],sort_keys=True).encode()).hexdigest()[:16]
    out=folder/'reports'/run
    metrics,settings,forecasts=compare(sets,epochs,out)
    report=dict(schema='pitwall-historical-1',source='fixture' if smoke else 'FastF1',run=run,
                epochs=epochs,features=SCHEMA,settings=settings,manifest=manifest,code_hashes=code,
                metrics=metrics,forecast_file='predictions.json')
    (out/'predictions.json').write_text(json.dumps(forecasts,allow_nan=False))
    (out/'report.json').write_text(json.dumps(report,indent=2,allow_nan=False))
    print('Report',out/'report.json')
    return report
if __name__=='__main__':
    ap=argparse.ArgumentParser()
    ap.add_argument('plan',type=Path);ap.add_argument('--epochs',type=int,default=12)
    a=ap.parse_args()
    if a.epochs<1:ap.error('Expected positive epochs')
    backtest(a.plan,a.epochs)
