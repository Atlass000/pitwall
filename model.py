"""A small shared GRU in NumPy. Each update sees all entrants, one state per car.
Time-major [ticks, field, features]. Weights are common to every driver.
"""
import numpy as np
FEATURES = ['rank_fraction','gap_30s','progress','age_20','soft','medium','hard',
            'wet_tyre','stopped','pace_delta','neutralised','rain','grid_fraction','stops_2']
def features(row, n, progress, neutral, wet):
    tyre=row['tyre']
    return [(row['rank']-1)/max(n-1,1), min(4,row['gap']/30),progress,
            row['age']/20,tyre=='S',tyre=='M',tyre=='H',tyre in ('I','W'),
            int(row['pit']),np.clip(row['pace']/2,-2,2),neutral,wet,
            (row['grid']-1)/max(n-1,1),row['stops']/2]

def sigmoid(x):
    return 1/(1+np.exp(-np.clip(x,-40,40)))
def softmax(x):
    a=np.exp(x-x.max(axis=-1,keepdims=True))
    return a/a.sum(axis=-1,keepdims=True)

class FieldGRU:
    def __init__(self,size=12,seed=22,n_features=len(FEATURES)):
        rng=np.random.default_rng(seed)
        self.h=size
        d=n_features+size+1
        self.w={k:rng.normal(0,1/np.sqrt(d),(d,size)) for k in 'zrg'}
        self.w['o']=rng.normal(0,.2,(size+1,2))
        self.v={k:np.zeros_like(p) for k,p in self.w.items()}
        self.m={k:np.zeros_like(p) for k,p in self.w.items()}
        self.step=0

    def forward(self,x):
        # Winner softmax across cars. Independent Bernoulli pit head per car.
        w=self.w
        t,n,_=x.shape
        h=np.zeros((n,self.h))
        out=[]; cache=[]
        one=np.ones((n,1))
        for a in x:
            u=np.hstack((one,a,h))
            z=sigmoid(u@w['z']); r=sigmoid(u@w['r'])
            v=np.hstack((one,a,r*h))
            g=np.tanh(v@w['g'])
            y=(1-z)*h+z*g
            b=np.hstack((one,y))
            out.append(b@w['o'])
            cache.append((u,v,h,z,r,g,b))
            h=y
        return np.stack(out),cache

    def predict(self,x,temp=1.):
        o,_=self.forward(x)
        return softmax(o[:,:,0]/temp),sigmoid(o[:,:,1])

    def gradients(self,x,winner,pit):
        o,c=self.forward(x)
        p=softmax(o[:,:,0])
        t,n=p.shape
        q=sigmoid(o[:,:,1])
        # Use only observed next-lap outcomes. NaN denotes censoring.
        valid=np.isfinite(pit)
        weight=2/max(valid.sum(),1)
        loss=-np.mean(np.log(np.maximum(1e-15,p[:,winner]))) + weight*np.sum(
            np.logaddexp(0,o[:,:,1][valid])-pit[valid]*o[:,:,1][valid])
        p[:,winner]-=1
        delta=np.stack((p/t,weight*np.where(valid,q-pit,0)),axis=-1)
        d={k:np.zeros_like(v) for k,v in self.w.items()}
        dh=np.zeros((n,self.h))
        for i in reversed(range(t)):
            u,v,h,z,r,g,b=c[i]
            d['o']+=b.T@delta[i]
            dy=dh+delta[i]@self.w['o'][1:].T
            dg=dy*z*(1-g*g)
            dz=dy*(g-h)*z*(1-z)
            drh=dg@self.w['g'][-self.h:].T
            dr=drh*h*r*(1-r)
            d['g']+=v.T@dg
            d['z']+=u.T@dz
            d['r']+=u.T@dr
            dh=dy*(1-z)+drh*r+dz@self.w['z'][-self.h:].T+dr@self.w['r'][-self.h:].T
        return loss,d

    def update(self,x,win,pit,lr=.006):
        loss,d=self.gradients(x,win,pit)
        self.step+=1
        clip=min(1,2/np.sqrt(1e-12+sum(np.sum(a*a) for a in d.values())))
        for k,g in d.items():
            g*=clip
            self.m[k]=.9*self.m[k]+.1*g
            self.v[k]=.999*self.v[k]+.001*g*g
            self.w[k]-=lr*(self.m[k]/(1-.9**self.step))/(np.sqrt(self.v[k]/(1-.999**self.step))+1e-8)
        return loss

def scores(p,q,win,pit):
    mask=np.isfinite(pit)
    return np.array([-np.log(np.maximum(p[:,win],1e-15)).mean(),
                     np.mean(np.sum((p-np.eye(p.shape[1])[win])**2,axis=1)),
                     np.mean(np.argmax(p,axis=1)==win),
                     np.mean((pit[mask]-q[mask])**2) if mask.any() else np.nan])

def train(train_set,validation,test,epochs=10):
    rng=np.random.default_rng(88)
    net=FieldGRU()
    for _ in range(epochs):
        for j in rng.permutation(len(train_set)):
            net.update(*train_set[j])
    logits=[(net.forward(x)[0][:,:,0],w) for x,w,_ in validation]
    temp=min(np.linspace(.55,2.5,40),key=lambda v:np.mean([
        -np.log(np.maximum(1e-15,softmax(z/v)[:,w])).mean() for z,w in logits]))
    prior=sum(np.nansum(y) for _,_,y in train_set)/max(1,sum(np.isfinite(y).sum() for _,_,y in train_set))
    results={'GRU':[],'rank':[],'uniform':[]}
    for x,w,y in test:
        p,q=net.predict(x,temp)
        results['GRU'].append(scores(p,q,w,y))
        rank=softmax(-.55*x[:,:,0]*(x.shape[1]-1))
        results['rank'].append(scores(rank,np.full_like(q,prior),w,y))
        results['uniform'].append(scores(np.ones_like(p)/p.shape[1],np.full_like(q,prior),w,y))
    return net,float(temp),{k:dict(zip(['log_loss','field_brier','top1','pit_brier'],np.nanmean(v,axis=0).round(6).tolist())) for k,v in results.items()}
