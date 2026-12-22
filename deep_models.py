"""Causal temporal convolution and optional same-cut attention, trained in NumPy.

Input [batch, time, entrant, feature]. No absolute car index or future padding.
Output channels: win logit, 5 first-stop hazard logits, 4 conditional tyre logits.
Only the synthetic generator supplies the future compound labels in this lab.
"""
import numpy as np
from model import FEATURES, sigmoid, softmax

DILATIONS = (1, 2, 4, 8)
COMPOUNDS = ('S', 'M', 'H', 'I')
H = 5

def targets(stops, compounds):
    """[time, car] -> risk-set labels. t=0 forecasts the first row of stops.
    A missing next observation censors all remaining offsets from that cut.
    compound = -1 if unknown or if the first stop falls outside the window.
    """
    t, n = stops.shape
    risk = np.full((t,n,H), np.nan)
    tyre = np.full((t,n), -1, int)
    alive = np.ones((t,n), bool)
    for k in range(min(H,t)):
        size = t-k
        seen = alive[:size] & np.isfinite(stops[k:])
        risk[:size,:,k] = np.where(seen,stops[k:],np.nan)
        event = seen & (stops[k:]==1)
        tyre[:size][event] = compounds[k:][event]
        alive[:size] = seen & ~event
    return risk,tyre

def pack(seed):
    from simulate import race
    (x,winner,pit),frames=race(seed)
    compounds=np.array([[COMPOUNDS.index(r['tyre']) for r in f['rows']] for f in frames[1:]])
    return x,np.eye(x.shape[1])[winner],*targets(pit,compounds)

def batch(items):
    return tuple(np.stack(v) for v in zip(*items))

def stop_distribution(q,remaining):
    """Convert discrete hazards to event masses and the probability of no stop
    through min(5, remaining). remaining is scalar or broadcastable to q[...,0].
    """
    effective=np.where(np.arange(H)<np.asarray(remaining)[...,None],q,0.)
    survival=np.cumprod(1-effective,axis=-1)
    first=effective*np.concatenate((np.ones_like(survival[...,:1]),survival[...,:-1]),axis=-1)
    return first,survival[...,-1]

def cross(a,b):
    return a.reshape(-1,a.shape[-1]).T @ b.reshape(-1,b.shape[-1])

class TemporalNet:
    def __init__(self,attention=False,width=16,seed=42,n_features=len(FEATURES)):
        self.attention=attention
        rng=np.random.default_rng(seed)
        def mat(n,m,scale=1.0):
            return rng.normal(0,scale/np.sqrt(n),(n,m))
        w={'embed':mat(n_features,width),'offset':np.zeros(width)}
        for i in range(len(DILATIONS)):
            w['now'+str(i)]=mat(width,width,.65)
            w['lag'+str(i)]=mat(width,width,.65)
            w['bias'+str(i)]=np.zeros(width)
        # Identical initial temporal and output weights in both variants.
        w.update(mix=mat(width*2,width),b_mix=np.zeros(width),
                 head=mat(width,1+H+len(COMPOUNDS)),bo=np.zeros(1+H+len(COMPOUNDS)))
        w['bo'][1:H+1]=-2.8
        if attention:
            w.update(query=mat(width,8,.65),key=mat(width,8,.65),value=mat(width,width,.65))
        self.w=w
        self.m={k:np.zeros_like(v) for k,v in w.items()}
        self.v={k:np.zeros_like(v) for k,v in w.items()}
        self.step=0

    def forward(self,x):
        w=self.w
        emb=np.tanh(x@w['embed']+w['offset'])
        h=emb
        layers=[]
        for i,d in enumerate(DILATIONS):
            k=str(i)
            z=h@w['now'+k]+w['bias'+k]
            z[:,d:]+=h[:,:-d]@w['lag'+k]
            a=np.tanh(z)
            layers.append((h,a))
            h=h+.55*a
        att=None
        if self.attention:
            q,k,v=(h@w[name] for name in ('query','key','value'))
            weights=softmax((q@k.swapaxes(-1,-2))/np.sqrt(q.shape[-1]))
            ctx=weights@v
            att=(q,k,v,weights,ctx)
            # Elementwise interactions let context affect cars differently.
            z=np.concatenate((h,h*ctx),axis=-1)
        else:
            z=np.concatenate((h,h*h),axis=-1)
        hidden=np.tanh(z@w['mix']+w['b_mix'])
        logits=hidden@w['head']+w['bo']
        return logits,(emb,layers,h,att,z,hidden)

    def loss_grad(self,x,win,risk,tyre):
        o,(emb,layers,h,att,z,hidden)=self.forward(x)
        w=self.w
        g={}
        do=np.zeros_like(o)
        y=win[:,None,:]
        p=softmax(o[...,0])
        count=p.shape[0]*p.shape[1]
        loss=-np.sum(y*np.log(np.maximum(p,1e-25)))/count
        do[...,0]=(p-y)/count

        u=o[...,1:1+H]
        valid=np.isfinite(risk)
        factor=4./max(1,valid.sum())
        loss+=factor*np.sum(np.logaddexp(0,u[valid])-u[valid]*risk[valid])
        do[...,1:1+H]=factor*np.where(valid,sigmoid(u)-risk,0)
        obs=tyre>=0
        c=softmax(o[...,1+H:])
        onehot=np.eye(len(COMPOUNDS))[np.maximum(tyre,0)]
        factor=.35/max(1,obs.sum())
        loss-=factor*np.sum(onehot[obs]*np.log(np.maximum(c[obs],1e-25)))
        do[...,1+H:]=factor*obs[...,None]*(c-onehot)
        axes=(0,1,2)
        g['head']=cross(hidden,do)
        g['bo']=do.sum(axis=axes)
        du=(do@w['head'].T)*(1-hidden**2)
        g['mix']=cross(z,du)
        g['b_mix']=du.sum(axis=axes)
        dh,other=np.split(du@w['mix'].T,2,axis=-1)
        if self.attention:
            q,k,v,weights,ctx=att
            dh=dh+other*ctx
            dc=other*h
            dv=weights.swapaxes(-2,-1)@dc
            da=dc@v.swapaxes(-2,-1)
            ds=weights*(da-(da*weights).sum(axis=-1,keepdims=True))/np.sqrt(q.shape[-1])
            dq=ds@k
            dk=ds.swapaxes(-2,-1)@q
            for name,d in zip(('query','key','value'),(dq,dk,dv)):
                g[name]=cross(h,d)
                dh+=d@w[name].T
        else:
            dh=dh+2*h*other
        for i in reversed(range(len(DILATIONS))):
            k=str(i)
            d=DILATIONS[i]
            past,a=layers[i]
            dz=.55*dh*(1-a*a)
            g['now'+k]=cross(past,dz)
            g['lag'+k]=cross(past[:,:-d],dz[:,d:])
            g['bias'+k]=dz.sum(axis=axes)
            dh=dh+dz@w['now'+k].T
            dh[:,:-d]+=dz[:,d:]@w['lag'+k].T
        de=dh*(1-emb*emb)
        g['embed']=cross(x,de)
        g['offset']=de.sum(axis=axes)
        return float(loss),g

    def update(self,*args,lr=.006):
        loss,g=self.loss_grad(*args)
        norm=np.sqrt(sum(float((v*v).sum()) for v in g.values()))
        self.step+=1
        for key,d in g.items():
            d=d*min(1,2/max(norm,1e-12))
            m=self.m[key]=.9*self.m[key]+.1*d
            v=self.v[key]=.999*self.v[key]+.001*d*d
            self.w[key]-=lr*(m/(1-.9**self.step))/(np.sqrt(v/(1-.999**self.step))+1e-8)
        return loss

    def predict(self,x,temperature=1.):
        o=self.forward(x)[0]
        return softmax(o[...,0]/temperature),sigmoid(o[...,1:1+H]),softmax(o[...,1+H:])

    def save(self,path,temperature):
        np.savez_compressed(path,**self.w,temperature=temperature)

    @classmethod
    def load(cls,path):
        with np.load(path,allow_pickle=False) as z:
            net=cls('query' in z,width=z['offset'].size,n_features=z['embed'].shape[0])
            net.w={k:z[k] for k in net.w}
            return net,float(z['temperature'])
