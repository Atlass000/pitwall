"""Optional network ingestion of permitted historical FastF1 sessions.
No synthetic fallback. Session cache and offline extract remain under local/.
"""
from pathlib import Path
import json,hashlib,csv,argparse,math
from datetime import datetime,timezone
import numpy as np
from model import FEATURES,features
from deep_models import targets
ROOT=Path('local/real_v4')
SCHEMA=FEATURES+['age_unknown','laps_behind','stale','rain_unknown','telemetry_missing',
                 'mean_speed','peak_speed','full_throttle','braking','mean_gear']
def digest(p):return hashlib.sha256(p.read_bytes()).hexdigest()
def plan(path):
    rows=[]
    with open(path,encoding='utf-8-sig') as f:
        for r in csv.DictReader(f):
            year,rd,laps=map(int,(r['year'],r['round'],r['laps']))
            k=['train','validation','test'].index(r['split'])
            if rows and ((year,rd)<=rows[-1][:2] or k<rows[-1][3]):raise ValueError('Require increasing event order and chronological splits')
            if not (1<=rd<=40 and 2<=laps<=150 and 2018<=year<=2100):raise ValueError('Invalid plan')
            rows.append((year,rd,laps,k))
    if not rows:raise ValueError('Empty race plan')
    return rows

def number(v):
    try:
        x=float(v)
        return x if math.isfinite(x) else None
    except (ValueError,TypeError):return None

def signals(tel):
    """Summaries are time-sample averages of one complete lap, with dropout checks."""
    t=np.array(tel['Time'].dt.total_seconds(),float)
    z=np.array([tel[k].to_numpy(dtype=float) for k in ['Speed','Throttle','Brake','nGear']])
    if len(t)<25 or not np.isfinite(z).all() or not np.isfinite(t).all():return None
    if np.diff(t).max()>1.5 or np.diff(t).min()<0 or t[-1]-t[0]<25:return None
    v,a,b,g=z
    return [float(v.mean()/300),float(v.max()/350),float((a>=95).mean()),float(b.mean()),float(g.mean()/8)]

def fetch(year,rd,nominal):
    import fastf1
    import pandas as pd
    cache=ROOT/'fastf1_cache';cache.mkdir(parents=True,exist_ok=True)
    fastf1.Cache.enable_cache(str(cache))
    s=fastf1.get_session(year,rd,'R')
    s.load(telemetry=True,weather=True,messages=True)
    def seconds(v):return None if pd.isna(v) else float(v.total_seconds())
    roster=[];winners=[];classified=None
    for _,r in s.results.iterrows():
        code=str(r['Abbreviation'])
        grid=number(r['GridPosition'])
        roster.append(dict(code=code,grid=int(grid or 0),team=str(r['TeamName'])))
        if number(r['Position'])==1:
            winners.append(code)
            classified=number(r.get('Laps'))
    if len(winners)!=1:raise ValueError('Missing or ambiguous classification')
    roster.sort(key=lambda r:r['code'])
    laps=[];errors=[]
    for _,lap in s.laps.iterlaps():
        end=seconds(lap['Time']);n=number(lap['LapNumber'])
        generated=lap.get('FastF1Generated',False)
        if end is None or n is None or n<1 or (pd.notna(generated) and bool(generated)):continue
        summary=None
        try:
            summary=signals(lap.get_car_data())
        except (ValueError,KeyError,TypeError,IndexError,AttributeError) as e:
            errors.append(type(e).__name__)
        laps.append(dict(code=str(lap['Driver']),lap=int(n),end=end,
                         lap_time=seconds(lap['LapTime']),pit=not pd.isna(lap['PitInTime']),
                         compound=str(lap['Compound']),age=number(lap['TyreLife']),
                         flag=str(lap['TrackStatus']),signals=summary))
    weather=[dict(t=seconds(r.Time),rain=bool(r.Rainfall)) for _,r in s.weather_data.iterrows()
             if not pd.isna(r.Time) and not pd.isna(r.Rainfall)]
    event=dict(origin='FastF1',year=year,round=rd,scheduled=nominal,winner=winners[0],roster=roster,
               title=str(s.event['EventName']),classified_laps=classified,laps=laps,weather=weather,version=fastf1.__version__,
               retrieved=datetime.now(timezone.utc).isoformat(),signal_errors=errors)
    if not any(row['signals'] is not None for row in laps):raise ValueError('No usable telemetry. Check FastF1 schema, session coverage and access.')
    return event

def build(event,lag=5.):
    """Build common-clock cuts. Start from pre-race roster. No eventual retirement filter."""
    roster=sorted(event['roster'],key=lambda r:r['code']);codes=[r['code'] for r in roster];n=len(codes)
    if len(set(codes))!=n or n<2 or event['winner'] not in codes:raise ValueError('Invalid roster')
    scheduled=event['scheduled']
    nominal=event.get('nominal_laps',scheduled)
    if not 2<=scheduled<=nominal<=150:raise ValueError('Invalid race distance')
    laps=sorted(event['laps'],key=lambda z:z['end'])
    by={c:{} for c in codes};first={}
    for r in laps:
        c=r['code'];k=r['lap']
        if c not in by or k in by[c]:raise ValueError('Unknown driver or repeated lap')
        by[c][k]=r
        first.setdefault(k,r['end'])
    if sorted(first)!=list(range(1,scheduled+1)):raise ValueError('Check race distance, shortened race or missing lap')
    if any(first[k+1]<=first[k] for k in range(1,scheduled)):raise ValueError('Bad timing order')
    weather=sorted(event['weather'],key=lambda r:r['t'])
    inputs=[];cuts=[];haz=[];nextc=[]
    for k in range(1,scheduled):
        cut=first[k]+lag
        if cut>=first[k+1]:raise ValueError('Reduce decision lag')
        observed=[[r for r in by[c].values() if r['end']<=cut] for c in codes]
        state=[v[-1] if v else None for v in observed]
        order=sorted(range(n),key=lambda j:(-state[j]['lap'],state[j]['end']) if state[j] else (0,roster[j]['grid'] or n))
        latest=[r for r in weather if r['t']<=cut and cut-r['t']<=120]
        wet=int(latest[-1]['rain']) if latest else 0
        flag=any(f in state[order[0]]['flag'] for f in '4567')
        pace=[]
        for records in observed:
            good=[r['lap_time'] for r in records if r['lap_time'] and not r['pit'] and r['flag']=='1']
            pace.append(float(np.median(good[-3:])) if good else None)
        center=float(np.median([v for v in pace if v is not None] or [0]))
        block=[];q=[];z=[]
        for j,c in enumerate(codes):
            r=state[j];h=r['lap'] if r else 0
            tyre={'SOFT':'S','MEDIUM':'M','HARD':'H','INTERMEDIATE':'I','WET':'W'}
            row=dict(grid=roster[j]['grid'] or n,rank=order.index(j)+1,gap=r['end']-first[h] if r else 0.,
                     pace=0 if pace[j] is None else pace[j]-center,age=(r['age'] or 0) if r else 0,
                     tyre=tyre.get(r['compound'],'?') if r else '?',pit=bool(r and r['pit']),
                     stops=sum(int(u['pit']) for u in observed[j]))
            sig=r['signals'] if r else None
            block.append(features(row,n,k/nominal,flag,wet)+[
                int(not r or r['age'] is None),min(3,k-h),min((cut-r['end'])/100,3) if r else 3.,
                int(not latest),int(sig is None),*(sig or [0]*5)])
            # Auxiliary targets use future records only here. Unknown laps are censored.
            y=np.full(5,np.nan);ty=-1
            if r and cut-r['end']<=150:
                for off in range(5):
                    u=by[c].get(h+off+1)
                    if not u or u['end']<=cut:break
                    y[off]=float(u['pit'])
                    if u['pit']:
                        new=by[c].get(h+off+2)
                        if new:ty={'SOFT':0,'MEDIUM':1,'HARD':2,'INTERMEDIATE':3}.get(new['compound'],-1)
                        break
            q.append(y);z.append(ty)
        inputs.append(block);haz.append(q);nextc.append(z);cuts.append(cut)
    x=np.array(inputs,float)
    if not np.isfinite(x).all():raise ValueError('Invalid input values')
    return dict(x=x,win=codes.index(event['winner']),haz=np.array(haz),tyre=np.array(nextc),codes=codes,cuts=cuts)

def anchors(event):
    data=build(event)
    nominal=event.get('nominal_laps',event['scheduled'])
    teams={r['code']:str(r['team']) for r in event['roster']}
    result=[]
    for k,(cut,x) in enumerate(zip(data['cuts'],data['x']),1):
        if nominal-k>44:continue
        live=[];omitted=[]
        for i,code in enumerate(data['codes']):
            rows=[r for r in event['laps'] if r['code']==code and r['end']<=cut]
            latest=max(rows,key=lambda r:r['end']) if rows else None
            tyre={'SOFT':'S','MEDIUM':'M','HARD':'H','INTERMEDIATE':'I'}.get(latest['compound']) if latest else None
            if (not latest or cut-latest['end']>145 or not tyre or latest['age'] is None or
                    k-latest['lap']>1 or latest['age']<0 or latest['age']>75):
                omitted.append(code);continue
            live.append(dict(code=code,team=teams[code],rank=int(round(x[i,0]*(len(data['codes'])-1)))+1,
                age=int(latest['age']),stops=int(x[i,13]*2),pace=float(2*x[i,9]),tyre=tyre,
                gap=float(x[i,1]*30),completed=latest['lap']))
        live.sort(key=lambda r:r['rank'])
        for j,r in enumerate(live):
            # A car without the leader's latest crossing can still be seconds behind.
            # Preserve its observed order and bound its estimated deficit by time since the leader crossed.
            lower=0 if j==0 else live[j-1]['gap']+.10
            if r['completed']<k:lower=max(lower,5.)
            r['gap']=round(max(lower,r['gap']),3)
            r['rank']=j+1
        if len(live)>=2:
            result.append(dict(lap=k,finish=nominal,cut_s=cut,rows=live,omitted=omitted,
                               rain=bool(x[0,11]),flag='SAFETY CAR' if x[0,10] else 'GREEN'))
    return dict(schema='pitwall-anchors-1',title=str(event['title']),source=event['origin'],frames=result)

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('plan',type=Path);ap.add_argument('--refresh',action='store_true')
    args=ap.parse_args()
    ROOT.mkdir(parents=True,exist_ok=True)
    for y,rd,laps,_ in plan(args.plan):
        print(f'Checking {y} round {rd} / {laps} scheduled laps',flush=True)
        file=ROOT/f'{y}_{rd:02}.json'
        if not file.exists() or args.refresh:
            e=fetch(y,rd,laps);build(e)
            raw=json.dumps(e,allow_nan=False).encode()
            version=ROOT/'versions'/hashlib.sha256(raw).hexdigest()
            version.parent.mkdir(exist_ok=True)
            version.write_bytes(raw)
            tmp=file.with_suffix('.tmp');tmp.write_bytes(raw);tmp.replace(file)
        e=json.loads(file.read_text())
        if (e['year'],e['round'],e['scheduled'])!=(y,rd,laps):raise ValueError('Plan mismatch')
        file.with_suffix('.anchors.json').write_text(json.dumps(anchors(e),allow_nan=False),encoding='utf8')
        print(y,rd,e['title'],'telemetry laps',sum(r['signals'] is not None for r in e['laps']),'/',len(e['laps']),digest(file))
if __name__=='__main__':main()
