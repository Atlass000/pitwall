"""Offline scenario models and grouped exact Shapley attribution for the original GRU."""
import json, math
from pathlib import Path
import numpy as np
from model import FieldGRU,sigmoid
from simulate import race
OUT=Path(__file__).parent/'data'/'v3'
TRACKS=[
 ('Meridian','Mixed corners',1.,1.,1.),
 ('Foundry','Tight street course',.49,1.7,1.10),
 ('Solstice','High speed',1.6,.75,1.4)]
# Predictor ordering is shared with race_ai.js.
NAMES={'pass3':['gap_s','pace_edge','places_back','tyre_advantage','wet','neutral'],
       'safety3':['wet','close_pairs_fraction','opening','recent_caution'],
       'mechanical':['heat','wear','progress','stops'],
       'incident':['wet','close_pairs_fraction','opening','neutral']}
def population(rng,n,track,kind):
    _,_,passing,crash,stress=track
    wet=rng.binomial(1,.24,n)
    neutral=rng.binomial(1,.09,n)
    density=rng.beta(2,5,n)
    opening=rng.binomial(1,.16,n)
    if kind=='pass3':
        gap=rng.gamma(1.2,1.9,n)
        edge=rng.normal(0,.8,n)
        back=1+rng.poisson(gap*.45,n)
        rubber=rng.uniform(-1,1,n)
        X=np.column_stack((gap,edge,back,rubber,wet,neutral))
        # Toy three-lap duel simulator. Counterfactual, both cars remain on track.
        passed=np.zeros(n,bool)
        for tick in range(3):
            stalled=neutral if tick==0 else (neutral*(rng.random(n)<.5))
            gap=np.maximum(0,gap-(.33+.6*edge+.32*rubber+rng.normal(0,.53,n))*(1-stalled))
            opportunity=(gap<1.1)&(stalled==0)
            passed|=opportunity&(rng.random(n)<sigmoid(-.6+.45*edge+.18*rubber-.43*(back-1)-.3*wet+1.8*np.log(passing)))
        return X,passed.astype(float)
    if kind=='safety3':
        recent=rng.binomial(1,.15,n)
        X=np.column_stack((wet,density,opening,recent))
        p=sigmoid(-3.8+1.2*wet+2*density+.87*opening-.45*recent+np.log(crash))
    elif kind=='mechanical':
        heat=rng.uniform(-.2,1.4,n);wear=rng.uniform(0,1.8,n)
        progress=rng.random(n);stops=rng.integers(0,5,n)
        X=np.column_stack((heat,wear,progress,stops))
        p=sigmoid(-5.75+.93*heat+.61*wear+.5*progress+.16*stops+np.log(stress))
    else:
        X=np.column_stack((wet,density,opening,neutral))
        p=sigmoid(-5.8+1.35*wet+1.6*density+.8*opening-1.1*neutral+np.log(crash))
    return X,rng.binomial(1,p).astype(float)
def fit(x,y):
    mu=x.mean(0);sd=np.maximum(x.std(0),1e-8)
    z=np.column_stack([np.ones(len(x)),(x-mu)/sd]);w=np.zeros(z.shape[1])
    for _ in range(16):
        p=sigmoid(z@w)
        g=z.T@(p-y)+.25*w
        h=z.T@((p*(1-p))[:,None]*z)+np.eye(len(w))*.25
        w-=np.linalg.solve(h,g)
    return np.r_[w[0]-mu@(w[1:]/sd),w[1:]/sd]
def fit_tracks():
    rng=np.random.default_rng(377)
    tracks=[]
    for tr in TRACKS:
        models={}
        for kind in NAMES:
            x,y=population(rng,36000,tr,kind)
            w=fit(x,y)
            a,b=population(rng,10000,tr,kind)
            pred=sigmoid(a@w[1:]+w[0])
            models[kind]=dict(weights=w.tolist(),brier=float(np.mean((pred-b)**2)),
                              prior_brier=float(np.mean((y.mean()-b)**2)),rate=float(b.mean()))
        tracks.append(dict(name=tr[0],style=tr[1],models=models))
    return tracks

GROUPS={'Running order':[0,1],'Tyres and stops':[3,4,5,6,7,8,13],
        'Recent pace':[9],'Starting grid':[12],'Race phase and weather':[2,10,11]}
def explain(net,temp,x):
    # Reference is a symmetric entrant field at dry green start. No future field moments.
    ref=np.zeros_like(x)
    ref[:,:,[0,1,3,4,5,6,7,8,9,12,13]]=x[:,:,[0,1,3,4,5,6,7,8,9,12,13]].mean(1,keepdims=True)
    d=len(GROUPS)
    vals=[]
    for mask in range(1<<d):
        z=ref.copy()
        for bit,ix in enumerate(GROUPS.values()):
            if mask>>bit&1:z[:,:,ix]=x[:,:,ix]
        vals.append(net.predict(z,temp)[0])
    phi=np.zeros((*x.shape[:2],d))
    for j in range(d):
        for m in range(1<<d):
            if m>>j&1:continue
            phi[:,:,j]+=(vals[m|(1<<j)]-vals[m])/(d*math.comb(d-1,m.bit_count()))
    np.testing.assert_allclose(vals[0]+phi.sum(-1),vals[-1],atol=1e-10)
    return phi
def write(name,data):
    OUT.mkdir(exist_ok=True,parents=True)
    (OUT/(name+'.js')).write_text('const '+name.upper()+'='+json.dumps(data,separators=(',',':'),allow_nan=False)+';',encoding='utf8')
def main():
    tracks=fit_tracks()
    with np.load(OUT.parent/'demo_weights.npz',allow_pickle=False) as z:
        net=FieldGRU()
        net.w={k:z[k] for k in net.w}
        x=race(900)[0][0]
        phi=explain(net,float(z['temperature']),x)
    write('circuit_models',dict(tracks=tracks,features=NAMES,groups=list(GROUPS),shap=phi.round(10).tolist()))
    for t in tracks:print(t['name'],[(k,round(v['brier'],5),round(v['prior_brier'],5)) for k,v in t['models'].items()])
if __name__=='__main__':main()
