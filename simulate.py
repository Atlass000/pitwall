"""Deliberately fictional equal-lap simulation. Times in seconds."""
import numpy as np
from model import features
CODES='ARI KAI REY LEO NIK IVA TOM ZEN RIO LUC ELI MAX NOA FIN BEA ADA ASH THE VAL SAM'.split()
TEAMS='Apex Meridian Comet Cobalt Ember Helix Orion Atlas Vela Quartz'.split()
LAPS=44
N=len(CODES)
PTS=np.array([25,18,15,12,10,8,6,4,2,1]+[0]*10)
def race(seed):
    rng=np.random.default_rng(seed)
    pace=np.repeat(rng.normal(0,.58,10),2)+rng.normal(0,.28,N)
    grid=np.argsort(np.argsort(pace+rng.normal(0,.47,N)))+1
    total=grid*.24
    tyre=rng.choice(list('SMH'),N,p=[.48,.41,.11])
    age=np.zeros(N,int); stops=np.zeros(N,int)
    targets={'S':14,'M':20,'H':26,'I':23}
    due=np.array([targets[c] for c in tyre])+rng.integers(-3,4,N)
    sc=int(rng.integers(9,29)) if rng.random()<.75 else 60
    rain=int(rng.integers(19,33)) if rng.random()<.35 else 60
    if seed==900: sc,rain=15,30
    history=[[] for _ in CODES]
    frames=[]; X=[]; Y=[]
    for lap in range(1,LAPS+1):
        neutral=sc<=lap<=sc+2
        wet=rain<=lap<rain+7
        if neutral: total=total.min()+.64*(total-total.min())
        old=tyre.copy()
        pit=((age>=due)&(lap<=LAPS-4)) | ((tyre=='I')!=wet)
        pit|=(neutral & (age>8) & (rng.random(N)<.38))
        pit|=(rng.random(N)<.002)
        service=np.zeros(N)
        for j in np.where(pit)[0]:
            tyre[j]='I' if wet else ('S' if LAPS-lap<13 else ('H' if old[j]!='H' else 'M'))
            due[j]=targets[tyre[j]]+rng.integers(-3,4)
            age[j]=0; stops[j]+=1
            service[j]=max(1.9,rng.normal(2.38+.035*(j//2),.21))+rng.exponential(.18)
        age+=1
        wear=np.array([{'S':.082,'M':.048,'H':.032,'I':.052}[c] for c in tyre])
        delta=np.array([{'S':-.58,'M':-.25,'H':.05,'I':0}[c] for c in tyre])
        base=87-.045*lap+pace+delta+age*wear+np.maximum(age-due,0)**2*.11+rng.normal(0,.34,N)+wet*7
        if neutral: base=111+rng.normal(0,.16,N)
        delay=pit*(10 if neutral else 18)+service
        tm=base+delay
        total+=tm
        order=np.argsort(total); rank=np.argsort(order)+1
        mid=np.median(base)
        rows=[]
        for j in range(N):
            if not neutral and not pit[j]:
                history[j].append(base[j]-mid)
            a=base[j]*.31+rng.normal(0,.13)
            b=base[j]*.39+rng.normal(0,.13)
            # service and transit are compressed into sector 3 in this toy
            rows.append(dict(rank=int(rank[j]),grid=int(grid[j]),gap=round(float(total[j]-total.min()),3),
                time=round(float(tm[j]),3),sectors=[round(float(k),3) for k in (a,b,tm[j]-a-b)],
                tyre=str(tyre[j]),age=int(age[j]),pit=bool(pit[j]),stops=int(stops[j]),
                service=round(float(service[j]),3),pace=round(float(np.mean(history[j][-4:] or [0])),3)))
        frames.append(dict(lap=lap,flag='SAFETY CAR' if neutral else 'GREEN',rain=wet,
                      air=24-lap//16,track=36-7*wet-lap//12,rows=rows))
        X.append([features(r,N,lap/LAPS,neutral,wet) for r in rows])
        Y.append(pit.astype(float))
    # Exclude the finish from win evaluation. The final lap is an observed target.
    return (np.array(X[:-1],float),int(order[0]),np.array(Y[1:])),frames

def championship(frames,draws=1500):
    """PL toy season. Condition on GRU winner, sample other places without replacement."""
    rng=np.random.default_rng(907)
    ability=-.155*np.arange(N)
    points=np.zeros(N,int)
    def award(score):return PTS[np.argsort(np.argsort(-score,axis=1),axis=1)]
    for _ in range(12):points+=award(ability+rng.gumbel(size=(1,N)))[0]
    # Common random numbers across frames
    future=sum(award(ability+rng.gumbel(size=(draws,N))) for _ in range(4))
    shock=rng.gumbel(size=(draws,N))
    tie=rng.random((draws,N))*.01
    u=rng.random(draws)
    for f in frames:
        ranks=np.array([r['rank'] for r in f['rows']])
        p=np.array([r['win'] for r in f['rows']])
        score=-(.13+.7*f['lap']/LAPS)*ranks+shock*(1-f['lap']/LAPS)
        score[np.arange(draws),np.minimum(np.searchsorted(p.cumsum(),u),N-1)]=1e3
        tally=points+award(score)+future+tie
        def chances(a):
            return (np.bincount(a.argmax(1),minlength=a.shape[1])/draws).tolist()
        f['wdc']=chances(tally); f['wcc']=chances(tally.reshape(draws,-1,2).sum(2))
        f['projected']=(points+PTS[ranks-1]).tolist()
    return points.tolist()
