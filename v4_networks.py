"""NumPy winner models. Batch x time x cars x features. No roster IDs."""
import numpy as np
from model import softmax

def flatprod(a,b):
    return a.reshape(-1,a.shape[-1]).T @ b.reshape(-1,b.shape[-1])

def adjacency(x):
    """Directed relation channels for nearest car ahead and behind, in entrant order."""
    n=x.shape[2]
    ranks=np.rint(x[...,0]*(n-1)).astype(int)
    if not np.all(np.sort(ranks,axis=2)==np.arange(n)):
        raise ValueError('Expected a complete ordering')
    diff=ranks[...,None]-ranks[...,None,:]
    distance=np.abs(x[...,1,None]-x[...,None,:,1])*30
    weights=.15+.85*np.exp(-distance/3.)
    return (diff==1)*weights,(diff==-1)*weights

def norm(x):
    z=x-x.mean(-1,keepdims=True)
    inv=(np.mean(z*z,-1,keepdims=True)+1e-5)**-.5
    return z*inv,inv

def normgrad(g,y,inv):
    return (g-g.mean(-1,keepdims=True)-y*(g*y).mean(-1,keepdims=True))*inv

def rotate(x):
    return x.swapaxes(-2,-3)

class WinnerNet:
    """Two-hop dynamic GNN or causal attention encoder with two attention heads."""
    def __init__(self,kind='graph',features=14,width=16,seed=163):
        if kind not in ['graph','transformer'] or width%2:raise ValueError(kind)
        self.kind=kind
        rng=np.random.default_rng(seed)
        def mat(i,j,s=1.):return rng.normal(0,s/i**.5,(i,j))
        self.w=w={'in':mat(features,width),'b':np.zeros(width),'out':mat(width,1)}
        if kind=='graph':
            for j in ['0','1']:
                w['msg'+j]=mat(3*width,width)
                w['bias'+j]=np.zeros(width)
        else:
            for name in ['Q','K','V','proj']:w[name]=mat(width,width,.65)
            w.update(up=mat(width,2*width),down=mat(2*width,width),
                     bu=np.zeros(2*width),bd=np.zeros(width))
        self.m={k:np.zeros_like(a) for k,a in w.items()}
        self.v={k:np.zeros_like(a) for k,a in w.items()}
        self.step=0

    def forward(self,x):
        w=self.w
        b,t,n,f=x.shape
        h0=np.tanh(x@w['in']+w['b'])
        h=h0
        if self.kind=='graph':
            a,r=adjacency(x)
            cache=[]
            for j in ['0','1']:
                u=np.concatenate((h,a@h,r@h),axis=-1)
                v=np.tanh(u@w['msg'+j]+w['bias'+j])
                cache.append((u,v))
                h=h+.8*v
            memory=(a,r,cache)
        else:
            # Two heads. Each car attends only to itself at present/past cuts.
            d=h.shape[-1]//2
            def heads(y):
                return rotate(y).reshape(b,n,t,2,d).swapaxes(2,3)
            q,k,v=[heads(h@w[name]) for name in ['Q','K','V']]
            att=softmax(np.where(np.tril(np.ones((t,t),bool)),(q@k.swapaxes(-1,-2))/d**.5,-1e20))
            context=rotate((att@v).swapaxes(2,3).reshape(b,n,t,d*2))
            y,iv=norm(h+context@w['proj'])
            ff=np.tanh(y@w['up']+w['bu'])
            h,iv2=norm(y+ff@w['down']+w['bd'])
            memory=(q,k,v,att,context,y,iv,ff,iv2)
        return (h@w['out'])[...,0],(h0,h,memory)

    def loss_grad(self,x,win):
        scores,(h0,h,memory)=self.forward(x)
        w=self.w
        p=softmax(scores)
        b,t,n=scores.shape
        targets=np.eye(n)[win][:,None,:]
        loss=-np.log(np.maximum(1e-30,(p*targets).sum(-1))).mean()
        ds=(p-targets)[...,None]/(b*t)
        g={'out':flatprod(h,ds)}
        dh=ds@w['out'].T
        if self.kind=='graph':
            a,r,cache=memory
            for j in ['1','0']:
                u,v=cache[int(j)]
                dz=.8*dh*(1-v*v)
                g['msg'+j]=flatprod(u,dz)
                g['bias'+j]=dz.sum((0,1,2))
                center,front,rear=np.split(dz@w['msg'+j].T,3,axis=-1)
                dh=dh+center+a.swapaxes(-2,-1)@front+r.swapaxes(-2,-1)@rear
        else:
            q,k,v,att,context,y,iv,ff,iv2=memory
            dout=normgrad(dh,h,iv2)
            g['down']=flatprod(ff,dout);g['bd']=dout.sum((0,1,2))
            df=(dout@w['down'].T)*(1-ff*ff)
            g['up']=flatprod(y,df);g['bu']=df.sum((0,1,2))
            dh=normgrad(dout+df@w['up'].T,y,iv)
            g['proj']=flatprod(context,dh)
            dc=rotate(dh@w['proj'].T).reshape(b,n,t,2,-1).swapaxes(2,3)
            dv=att.swapaxes(-1,-2)@dc
            da=dc@v.swapaxes(-1,-2)
            dz=att*(da-(da*att).sum(-1,keepdims=True))/q.shape[-1]**.5
            for name,u in [('Q',dz@k),('K',dz.swapaxes(-1,-2)@q),('V',dv)]:
                du=rotate(u.swapaxes(2,3).reshape(b,n,t,-1))
                g[name]=flatprod(h0,du)
                dh+=du@w[name].T
        dz=dh*(1-h0*h0)
        g['in']=flatprod(x,dz);g['b']=dz.sum((0,1,2))
        return float(loss),g

    def update(self,x,win,lr=.005):
        loss,g=self.loss_grad(x,win)
        s=min(1.,2/(sum((a*a).sum() for a in g.values())**.5+1e-8))
        self.step+=1
        for k,v in self.w.items():
            a=g[k]*s
            m=self.m[k]=.9*self.m[k]+.1*a
            z=self.v[k]=.999*self.v[k]+.001*a*a
            v-=lr*(m/(1-.9**self.step))/(np.sqrt(z/(1-.999**self.step))+1e-8)
        return loss

    def save(self,file,temp):
        np.savez_compressed(file,**self.w,temperature=temp,kind=self.kind)

    @classmethod
    def load(cls,file):
        with np.load(file,allow_pickle=False) as z:
            model=cls(str(z['kind']),*z['in'].shape)
            model.w={k:z[k] for k in model.w}
            return model,float(z['temperature'])

def calibrate(validation):
    def loss(t):
        return np.mean([-np.log(np.maximum(1e-20,softmax(o/t)[:,j])).mean() for o,j in validation])
    return float(min(np.arange(.45,2.51,.05),key=loss))
