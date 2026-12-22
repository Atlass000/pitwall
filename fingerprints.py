"""Masked reconstruction pretraining. Same program for synthetic data or local FastF1 CSVs."""
import argparse,csv,json
from pathlib import Path
import numpy as np
from v3_models import write
from simulate import CODES
CHANNELS=['speed_kmh','throttle_pct','brake','gear']
def synthetic():
    rng=np.random.default_rng(948)
    curves=[]; labels=[]
    d=np.arange(128)/128
    for repeat in range(24):
        for j,name in enumerate(CODES):
            shift=.006*np.sin(j)+rng.normal(0,.001)
            u=(d+shift)*np.pi
            bends=.82*np.sin(5*u)**6+.21*np.sin(11*u)**6
            speed=321-156*bends-1.2*(j//2)+5*np.sin(j*4)*bends+rng.normal(0,2,len(d))
            brake=(np.diff(speed,prepend=speed[-1])<-(8+2*np.cos(j))).astype(float)
            throttle=(1-brake)*np.clip(105-(70+12*np.sin(j))*bends+rng.normal(0,2,len(d)),0,100)
            gear=np.clip(np.round(speed/40),1,8)
            curves.append(np.column_stack((speed,throttle,brake,gear)))
            labels.append(name)
    return np.array(curves),labels
def read_csv(path):
    with path.open(encoding='utf-8-sig') as f:
        rows=list(csv.DictReader(f))
    if len(rows)<32:raise ValueError('Too few samples: '+str(path))
    d=np.asarray([float(r['distance_fraction']) for r in rows])
    if not np.isfinite(d).all() or (np.diff(d)<0).any() or d[0]>.01 or d[-1]<.99:raise ValueError('Bad distance')
    grid=np.arange(128)/128
    data=[]
    for key in CHANNELS:
        a=np.asarray([float(r[key]) for r in rows])
        if not np.isfinite(a).all():raise ValueError('Invalid channel')
        data.append(np.interp(grid,d,a) if key in CHANNELS[:2] else a[np.maximum(0,np.searchsorted(d,grid,'right')-1)])
    return np.array(data).T
def fit(train,test,seed=12):
    rng=np.random.default_rng(seed)
    mu=train.mean((0,1));std=np.maximum(train.std((0,1)),1e-6)
    def windows(a):
        a=(a-mu)/std
        return np.stack([np.roll(a,-k,axis=1) for k in range(-4,5)],axis=2).reshape(-1,36)
    x=windows(train);hold=windows(test)
    # 9-bin local encoder. Each patch hides the centre and one adjacent bin.
    def masked(z,side):
        result=z.copy();result[:,16:20]=0
        result[:,16+4*side:20+4*side]=0
        return result
    w=[rng.normal(0,.15,(36,12)),np.zeros(12),rng.normal(0,.23,(12,4)),np.zeros(4)]
    m=[np.zeros_like(a) for a in w];v=[a.copy() for a in m]
    for step in range(1,1101):
        a,b,c,d=w
        z=x[rng.integers(0,len(x),256)]
        inp=masked(z,1 if step%2 else -1)
        h=np.tanh(inp@a+b)
        err=(h@c+d-z[:,16:20])/len(z)
        dh=(err@c.T)*(1-h*h)
        for i,g in enumerate((inp.T@dh,dh.sum(0),h.T@err,err.sum(0))):
            m[i]=.9*m[i]+.1*g;v[i]=.999*v[i]+.001*g*g
            w[i]-=.004*(m[i]/(1-.9**step))/(np.sqrt(v[i]/(1-.999**step))+1e-8)
    a,b,c,d=w
    pred=np.tanh(masked(hold,1)@a+b)@c+d
    rmse=np.sqrt(np.mean((pred-hold[:,16:20])**2,axis=0))*std
    # Reconstruct continuous centre by averaging the nearest visible bins.
    interp=(2*hold[:,12:16]+hold[:,24:28])/3
    base=np.sqrt(np.mean((interp-hold[:,16:20])**2,axis=0))*std
    def encode(data):
        y=np.tanh(masked(windows(data),1)@a+b).reshape(len(data),128,12)
        return np.concatenate((y.mean(1),y.std(1)),axis=1)
    return [*w,mu,std],encode(test),dict(rmse=rmse.tolist(),linear_rmse=base.tolist(),train_laps=len(train),holdout_laps=len(test))
def run(train,test,labels,synthetic_mode):
    w,z,metrics=fit(train,test)
    result=dict(simulated=synthetic_mode,metrics=metrics,channels=CHANNELS,labels=labels,embedding=z.round(8).tolist(),
                stats=[[float(s[:,0].max()),float((s[:,1]>=95).mean()),float(s[:,2].mean()),float(np.count_nonzero(np.diff(s[:,3])))] for s in test])
    if synthetic_mode:
        write('fingerprint_data',result)
        folder=Path('data/v3')
    else:
        folder=Path('local/fingerprints');folder.mkdir(exist_ok=True,parents=True)
        (folder/'comparison.json').write_text(json.dumps(result,allow_nan=False),encoding='utf8')
    np.savez_compressed(folder/'encoder.npz',*w)
    print(metrics)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('--train',nargs='+',type=Path)
    ap.add_argument('--test',nargs='+',type=Path)
    args=ap.parse_args()
    if not (args.train or args.test):
        x,y=synthetic();run(x[:-20],x[-20:],y[-20:],True)
    else:
        if not args.train or not args.test:ap.error('Specify prior-session --train and later-session --test files')
        import hashlib
        allfiles=args.train+args.test
        if len(set(hashlib.sha256(p.read_bytes()).digest() for p in allfiles))!=len(allfiles):ap.error('Duplicate lap file')
        run(np.array([read_csv(p) for p in args.train]),np.array([read_csv(p) for p in args.test]),[p.stem for p in args.test],False)
if __name__=='__main__':main()
