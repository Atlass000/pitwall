"""Distil a small dynamic-programming strategy into a NumPy decision network.

All conditions are artificial. The teacher has a known transition model.
State: laps left, age of current medium, current flag, circuit parameters.
Actions: wait one lap or change to soft / hard now. At most one optional stop.
"""
from pathlib import Path
import csv,json
import numpy as np
from model import softmax

OUT=Path(__file__).parent/'data'/'deep'
AGE=48
MAX_H=18
LABELS=['wait','soft','hard']

def circuits(rng,count):
    # Wear multiplier, green loss, neutral discount, caution onset, continuation.
    return rng.uniform([.7,16,5,.012,.4],[1.5,26,11,.095,.84],(count,5))

def states(params,h,age,flag):
    w,l,d,p,s=params.T
    return np.column_stack([h/9-1,age/18-1,flag, (w-1.1)/.4,(l-21)/5,
                            (d-8)/3,(p-.05)/.05,(s-.62)/.22])

def tree(params):
    """Exact expected incremental times. Each column uses the same future flag chain.
    A neutral lap attenuates tyre-related time costs. Base circuit pace cancels.
    Rows are scenarios, columns flag and age respectively.
    """
    wear,lane,discount,p_on,p_stay=[v[:,None,None] for v in params.T]
    neutral=np.array([0,1])[None,:,None]
    age=np.arange(AGE)[None,None,:]
    p=np.where(neutral,p_stay,p_on)
    def future(v):
        moved=v[:,:,np.minimum(np.arange(AGE)+1,AGE-1)]
        return moved[:,0:1]*(1-p)+moved[:,1:2]*p
    def cost(kind):
        offset,slope,cliff={'M':(-.24,.048,19),'S':(-.58,.08,12),'H':(.07,.03,26)}[kind]
        return (1-.78*neutral)*(offset+wear*(slope*(age+1)+.068*np.maximum(age+1-cliff,0)**2))
    zero=np.zeros((len(params),2,AGE))
    hard=soft=value=zero
    actions=[]
    for _ in range(MAX_H):
        soft=cost('S')+future(soft)
        hard=cost('H')+future(hard)
        wait=cost('M')+future(value)
        loss=lane-neutral*discount
        q=np.stack([wait,np.broadcast_to(loss+soft[:,:,:1],wait.shape),
                    np.broadcast_to(loss+hard[:,:,:1],wait.shape)],axis=-1)
        value=q.min(-1)
        actions.append(q)
    return actions,cost('M'),future

def examples(rng,n):
    # All cutoff states have at most 28 laps on entry, so the age cap never binds.
    param=circuits(rng,n)
    h=rng.integers(1,MAX_H+1,n)
    a=rng.integers(1,29,n)
    f=rng.integers(0,2,n)
    q=np.zeros((n,3))
    for start in range(0,n,200):
        sl=slice(start,min(n,start+200))
        table=np.array(tree(param[sl])[0])
        q[sl]=table[h[sl]-1,np.arange(len(h[sl])),f[sl],a[sl]]
    return states(param,h,a,f),q

class Policy:
    def __init__(self):
        rng=np.random.default_rng(31)
        self.w=[]
        for i,o in [(8,32),(32,16),(16,3)]:
            self.w.extend([rng.normal(0,1/np.sqrt(i),(i,o)),np.zeros(o)])
    def run(self,x):
        a,b,c,d,e,f=self.w
        u=np.tanh(x@a+b)
        v=np.tanh(u@c+d)
        return u,v,softmax(v@e+f)
    def fit(self,x,q):
        rng=np.random.default_rng(42)
        y=softmax(-q/.4) # nearby actions receive partial credit, measured in seconds
        m=[np.zeros_like(w) for w in self.w]
        v=[np.zeros_like(w) for w in self.w]
        t=0
        for epoch in range(28):
            for idx in np.array_split(rng.permutation(len(x)),80):
                t+=1
                a,b,c,d,e,f=self.w
                z=x[idx]
                l1,l2,p=self.run(z)
                d3=(p-y[idx])/len(idx)
                d2=(d3@e.T)*(1-l2*l2)
                d1=(d2@c.T)*(1-l1*l1)
                for i,g in enumerate([z.T@d1,d1.sum(0),l1.T@d2,d2.sum(0),l2.T@d3,d3.sum(0)]):
                    m[i]=.9*m[i]+.1*g
                    v[i]=.999*v[i]+.001*g*g
                    rate=.005 if epoch<21 else .001
                    self.w[i]-=rate*(m[i]/(1-.9**t))/(np.sqrt(v[i]/(1-.999**t))+1e-8)

def evaluate(params,policy):
    # Evaluate decisions recursively. After waiting, the learner must act again.
    # The oracle value is never supplied to the learner.
    n=len(params)
    table,stay,future=tree(params)
    neural=np.zeros_like(stay); rule=np.zeros_like(stay)
    rows=[]
    j,f,a=np.indices(stay.shape)
    for h,q in enumerate(table,1):
        x=states(params[j.ravel()],np.full(j.size,h),a.ravel(),f.ravel())
        choice=policy.run(x)[2].argmax(1).reshape(stay.shape)
        threshold=np.where((a>=20)&(h>=5),1+(h>11),0)
        def evaluate_action(which,past):
            return np.where(which==0,stay+future(past),q[j,f,a,which])
        neural=evaluate_action(choice,neural)
        rule=evaluate_action(threshold,rule)
        # Each held-out circuit contributes one entry state, stratified by horizon.
        for i in range(h-1,n,MAX_H):
            flag=int((i//MAX_H)%2)
            age=1+(i*17+i//MAX_H)%28
            k=(i,flag,age)
            actions=q[k]
            best=int(np.argmin(actions))
            rows.append(dict(scenario=i,horizon=h,age=age,neutral=flag,
                       wear_multiplier=params[i,0],lane_loss=params[i,1],neutral_discount=params[i,2],
                       caution_onset=params[i,3],caution_continues=params[i,4],
                       teacher=LABELS[best],network=LABELS[choice[k]],fixed=LABELS[threshold[k]],
                       wait_s=actions[0],soft_s=actions[1],hard_s=actions[2],
                       network_regret_s=max(0.,float(neural[k]-actions[best])),
                       fixed_regret_s=max(0.,float(rule[k]-actions[best]))))
    return rows

def main():
    OUT.mkdir(exist_ok=True)
    rng=np.random.default_rng(950)
    x,q=examples(rng,16000)
    model=Policy();model.fit(x,q)
    np.savez_compressed(OUT/'policy.npz',*model.w)
    rows=evaluate(circuits(np.random.default_rng(312),720),model)
    with (OUT/'policy_scenarios.csv').open('w',newline='') as f:
        w=csv.DictWriter(f,fieldnames=list(rows[0]));w.writeheader();w.writerows(rows)
    results={}
    for key in ['network','fixed']:
        regret=np.array([r[key+'_regret_s'] for r in rows])
        results[key]=dict(agreement=float(np.mean([r[key]==r['teacher'] for r in rows])),
            mean_regret_s=float(regret.mean()),p90_regret_s=float(np.quantile(regret,.9)),
            worst_regret_s=float(regret.max()))
    report=dict(simulated=True,training_states=len(x),evaluation_scenarios=len(rows),results=results)
    print(json.dumps(report,indent=2))
    (OUT/'policy_summary.json').write_text(json.dumps(report,indent=2))
    payload=dict(report=report,rows=sorted(rows,key=lambda r:-r['network_regret_s']))
    (OUT/'policy.js').write_text('const POLICY_LAB='+json.dumps(payload,separators=(',',':'),allow_nan=False)+';')
if __name__=='__main__':main()
