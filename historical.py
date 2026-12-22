"""Reduced timing-only benchmark from Jolpica. Archive approximation, not a live clock."""
import csv,json,argparse
from pathlib import Path
import numpy as np
from model import train,features,FEATURES

def seconds(text):
    parts=str(text).split(':')
    return sum(float(v)*60**k for k,v in enumerate(reversed(parts)))

def rows(folder,name,field):
    for page in json.loads((folder/(name+'.json')).read_text()):
        for race in page['RaceTable']['Races']:
            yield from race.get(field,[])

def build(folder,scheduled):
    results=list(rows(folder,'results','Results'))
    laps=list(rows(folder,'laps','Laps'))
    pits=list(rows(folder,'pitstops','PitStops'))
    if not laps or not pits:raise ValueError('No laps or pit coverage')
    win=next(r['Driver']['driverId'] for r in results if r['position']=='1')
    grid={r['Driver']['driverId']:int(r['grid']) for r in results}
    by={}
    for group in laps:
        k=int(group['number'])
        for r in group['Timings']:
            key=r['driverId']
            if k in by.setdefault(key,{}):raise ValueError('Duplicate lap')
            by[key][k]=seconds(r['time'])
    if max(max(v) for v in by.values())!=scheduled:raise ValueError('Shortened or incorrect distance. Review separately')
    ids=sorted(i for i,v in by.items() if 1 in v)
    if len(ids)<10 or win not in ids:raise ValueError('Incomplete start')
    dur=[]; clock=[]
    for key in ids:
        d=by[key]
        if sorted(d)!=list(range(1,len(d)+1)):raise ValueError('Missing lap inside a stint')
        dur.append(np.array(list(map(d.get,sorted(d)))))
        clock.append(np.cumsum(dur[-1]))
    stops={(r['driverId'],int(r['lap'])) for r in pits}
    X=[];Y=[]
    for k in range(1,scheduled):
        # first arrival on lap k + 10 s. Snapshot is skipped if the leader advances again.
        cut=min(c[k-1] for c in clock if len(c)>=k)+10
        done=[int(np.searchsorted(c,cut,side='right')) for c in clock]
        if min(done)==0 or max(done)>k:continue
        rank_order=sorted(range(len(ids)),key=lambda j:(-done[j],clock[j][done[j]-1]))
        # time deficit at the last common crossing for each car, not track distance
        ref=[min(c[h-1] for c in clock if len(c)>=h) for h in done]
        recent=[np.median(v[max(0,h-3):h]) for v,h in zip(dur,done)]
        mid=np.median(recent)
        frame=[]; label=[]
        for j,key in enumerate(ids):
            h=done[j]; earlier=[l for i,l in stops if i==key and l<=h]
            row=dict(rank=rank_order.index(j)+1,grid=grid[key] or len(ids),gap=clock[j][h-1]-ref[j],
                age=h-max(earlier,default=0),tyre='?',pit=h in earlier,stops=len(earlier),pace=recent[j]-mid)
            frame.append(features(row,len(ids),k/scheduled,0,0))
            # Label is membership in the next numbered pit lap, not seconds to pit entry.
            label.append(float((key,h+1) in stops) if h<len(dur[j]) else np.nan)
        X.append(frame);Y.append(label)
    if len(X)<scheduled*.7:raise ValueError('Low coverage')
    return np.asarray(X,float),ids.index(win),np.asarray(Y,float)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('plan',help='CSV with year,round,laps,split columns, sorted by date')
    a=ap.parse_args()
    sets={s:[] for s in ['train','validation','test']}
    events=[]; prev=None
    with open(a.plan,encoding='utf-8-sig') as file:
        for r in csv.DictReader(file):
            ev=int(r['year']),int(r['round'])
            if prev and (ev<=prev[0] or list(sets).index(r['split'])<prev[1]):raise ValueError('Duplicate or chronological split violation')
            prev=ev,list(sets).index(r['split'])
            folder=Path('local/views/jol')/str(ev[0])/str(ev[1])
            block=build(folder,int(r['laps']))
            sets[r['split']].append(block)
            events.append([*ev,r['split'],len(block[0]),block[0].shape[1]])
    if not all(sets.values()):raise ValueError('Need train, validation and test races')
    net,t,report=train(*sets.values())
    np.savez('local/timing_only.npz',**net.w,temperature=t)
    Path('local/timing_metrics.json').write_text(json.dumps(dict(events=events,features=FEATURES,metrics=report,temperature=t),indent=2))
    print(report)
if __name__=='__main__':main()
