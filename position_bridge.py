"""Convert local OpenF1 position records + an explicit pre-event ledger into board snapshots.
For an authorized local stream use --follow on an atomically updated cumulative JSON array.
No login, remote requests or external transmissions.
"""
import argparse,csv,json,math,time
from datetime import datetime,timezone
from pathlib import Path
def load_ledger(p):
    with p.open(encoding='utf-8-sig') as f:rows=list(csv.DictReader(f))
    result={}
    for r in rows:
        i=int(r['driver_number'])
        if i in result or not math.isfinite(float(r['before'])):raise ValueError('Invalid driver or points')
        result[i]=dict(code=r['code'],team=r['team'],before=float(r['before']))
    if len(result)<2:raise ValueError('Enter at least two cars')
    return result
def orders(data,ledger):
    def ts(r):
        d=datetime.fromisoformat(r['date'].replace('Z','+00:00'))
        if d.tzinfo is None:raise ValueError('Use UTC offsets')
        return d.astimezone(timezone.utc)
    if len({r.get('session_key') for r in data})>1:raise ValueError('Do not mix sessions')
    ranks={};previous=None
    import itertools
    for when,group in itertools.groupby(sorted(data,key=ts),key=ts):
        for row in group:
            car=int(row['driver_number'])
            if car not in ledger:raise ValueError('Unknown car in stream. Check the roster.')
            if row['position'] is not None:ranks[car]=int(row['position'])
        if sorted(ranks.values())!=list(range(1,len(ledger)+1)):continue
        key=tuple(ranks[i] for i in ledger)
        if key==previous:continue
        previous=key
        yield dict(label='Local positions '+when.isoformat(),entries=[dict(rank=ranks[i],**ledger[i]) for i in ledger])
def publish(snapshot,path):
    path.parent.mkdir(exist_ok=True,parents=True)
    # Ignore late identical events. Each newly published order gets a larger sequence.
    serial=time.time_ns()//1000000
    if path.exists():
        old=json.loads(path.read_text(encoding='utf8'))
        if old.get('entries')==snapshot['entries'] and old.get('label')==snapshot['label']:return
        serial=max(old['seq']+1,serial)
    temp=path.with_suffix('.tmp')
    temp.write_text(json.dumps(dict(seq=serial,**snapshot),allow_nan=False),encoding='utf8')
    temp.replace(path)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('positions',type=Path)
    ap.add_argument('ledger',type=Path)
    ap.add_argument('--follow',action='store_true')
    ap.add_argument('--seconds',type=float,default=2.5)
    a=ap.parse_args()
    if a.seconds<.25:ap.error('Use at least .25 seconds')
    out=Path('local/standings.json')
    ledger=load_ledger(a.ledger)
    last=None
    while True:
        modified=a.positions.stat().st_mtime_ns
        if modified!=last:
            data=json.loads(a.positions.read_text(encoding='utf-8-sig'))
            frames=list(orders(data,ledger))
            if not frames:print('Waiting for a complete, unique classification.')
            elif a.follow:publish(frames[-1],out)
            else:
                for frame in frames:
                    publish(frame,out)
                    print(frame['label'],flush=True)
                    if frame is not frames[-1]:time.sleep(a.seconds)
            last=modified
        if not a.follow:break
        time.sleep(a.seconds)
if __name__=='__main__':main()
