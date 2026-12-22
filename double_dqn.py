"""Double DQN in a synthetic 44-lap single-car tyre-management environment.
The policy observes only the current weather and caution. Positive reward is faster.
"""
from pathlib import Path
import numpy as np,json
OUT=Path(__file__).parent/'data'/'v4'
L=44
ACTIONS=['Stay out','Soft','Medium','Hard','Intermediate']

def features(rem,age,tyre,wet,neutral,wear):
    return np.column_stack((np.broadcast_to(rem/44,age.shape),age/25,np.eye(4)[tyre],wet,neutral,wear-1,
        (tyre==3)!=wet,np.maximum(age-np.array([14,20,26,18])[tyre],0)/8))

def world(seed,n):
    rng=np.random.default_rng(seed)
    when=rng.integers(7,32,n); duration=rng.integers(4,13,n)
    rain=rng.random(n)<.42
    caution=rng.integers(3,38,n); flag=rng.random(n)<.64
    ix=np.arange(L)[:,None]
    return dict(wet=(ix>=when)&(ix<when+duration)&rain,
                neutral=(ix>=caution)&(ix<caution+3)&flag,
                wear=rng.uniform(.78,1.24,n),initial=rng.integers(0,3,n),
                loss=rng.normal(0,.42,(L,n)))

def step(tyre,age,action,wet,neutral,wear,noise):
    stop=action!=0
    tyre=np.where(stop,action-1,tyre)
    age=np.where(stop,1,age+1)
    life=np.array([14,20,26,18])[tyre]
    pace=np.array([-.58,-.25,.05,0.])[tyre]+wear*(
            np.array([.082,.048,.032,.052])[tyre]*age+.10*np.maximum(0,age-life)**2)
    penalty=np.where((tyre==3)!=wet,np.where(wet,6.,3.),0.)
    cost=(pace+penalty)*np.where(neutral,.28,1.)+stop*(np.where(neutral,12.6,20.6)+noise+.45)
    return tyre,age,cost

def init():
    rng=np.random.default_rng(17)
    w=[]
    for a,b in [(11,48),(48,32),(32,5)]:
        w.extend([rng.normal(0,1/np.sqrt(a),(a,b)),np.zeros(b)])
    return w

def net(x,w):
    a,b,c,d,e,f=w
    u=np.maximum(0,x@a+b)
    v=np.maximum(0,u@c+d)
    return u,v,v@e+f

def train(groups=90):
    rng=np.random.default_rng(818)
    w=init();slow=[a.copy() for a in w]
    m=[np.zeros_like(a) for a in w];v=[a.copy() for a in m]
    n=64;B=192;capacity=60000;idx=np.arange(B)
    memory=np.empty((capacity,25))
    total=0;updates=0
    for g in range(groups):
        env=world(7000+g,n)
        tyre=env['initial'];age=np.zeros(n)
        for t in range(L):
            def obs(s):return features(L-s,age,tyre,env['wet'][s],env['neutral'][s],env['wear'])
            x=obs(t)
            action=net(x,w)[2].argmax(1)
            explore=rng.random(n)<max(.035,.50-g/130)
            action=np.where(explore,rng.integers(0,5,n),action)
            tyre,age,cost=step(tyre,age,action,env['wet'][t],env['neutral'][t],env['wear'],env['loss'][t])
            xn=obs(t+1) if t<L-1 else np.zeros_like(x)
            memory[(np.arange(n)+total)%capacity]=np.column_stack((x,action,-cost/20,np.full(n,int(t<L-1)),xn))
            total+=n
            if total<1024:continue
            sample=memory[rng.integers(0,min(total,capacity),B)]
            states=sample[:,:11];act=sample[:,11].astype(int);r=sample[:,12];alive=sample[:,13]
            next_x=sample[:,14:]
            # Online selection, delayed-target evaluation. Terminal states do not bootstrap.
            greedy=net(next_x,w)[2].argmax(1)
            target=r+.995*alive*net(next_x,slow)[2][idx,greedy]
            h,z,q=net(states,w)
            err=np.zeros_like(q);err[idx,act]=np.clip(q[idx,act]-target,-1,1)/B
            dz=(err@w[4].T)*(z>0)
            dh=(dz@w[2].T)*(h>0)
            updates+=1
            for i,grad in enumerate((states.T@dh,dh.sum(0),h.T@dz,dz.sum(0),z.T@err,err.sum(0))):
                m[i]=.9*m[i]+.1*grad;v[i]=.999*v[i]+.001*grad*grad
                w[i]-=.0018*(m[i]/(1-.9**updates))/(np.sqrt(v[i]/(1-.999**updates))+1e-8)
                slow[i]=.98*slow[i]+.02*w[i]
        if (g+1)%30==0:print('DDQN group',g+1,flush=True)
    return w

def evaluate(w,env,rule=False):
    tyre=env['initial'];age=np.zeros_like(tyre);costs=[];calls=[]
    for t in range(L):
        wet=env['wet'][t];flag=env['neutral'][t];rem=L-t
        if rule:
            action=np.where((tyre==3)!=wet,np.where(wet,4,np.where(rem<=14,1,3)),
                np.where((~wet)&(age>=np.array([14,20,26,18])[tyre])&(rem>4),np.where(rem<=14,1,3),0))
        else:action=net(features(rem,age,tyre,wet,flag,env['wear']),w)[2].argmax(1)
        tyre,age,cost=step(tyre,age,action,wet,flag,env['wear'],env['loss'][t])
        costs.append(cost);calls.append(action)
    return np.sum(costs,axis=0),np.sum(np.array(calls)!=0,axis=0)

def main():
    OUT.mkdir(exist_ok=True,parents=True)
    w=train();env=world(9083,512)
    p,sp=evaluate(w,env);r,sr=evaluate(w,env,True)
    delta=p-r
    def report(mask):
        z=delta[mask]
        return dict(n=len(z),delta=float(z.mean()),p10=float(np.quantile(z,.1)),p90=float(np.quantile(z,.9)),
                    faster=float(np.mean(z<0)),tie=float(np.mean(z==0)),policy_stops=float(sp[mask].mean()),rule_stops=float(sr[mask].mean()))
    wet=env['wet'].any(0)
    stats=dict(all=report(np.ones(len(p),bool)),wet=report(wet),dry=report(~wet))
    print(stats)
    np.savez_compressed(OUT/'double_dqn.npz',*w)
    (OUT/'ddqn.js').write_text('const DDQN='+json.dumps(dict(stats=stats,actions=ACTIONS,w=[a.tolist() for a in w]),separators=(',',':'),allow_nan=False)+';')
    np.savetxt(OUT/'policy_test.csv',np.column_stack((wet,p,r,sp,sr)),delimiter=',',header='wet,ddqn_cost,rule_cost,ddqn_stops,rule_stops',comments='')
if __name__=='__main__':main()
