"""Inspect a downloaded OpenF1 session. No network calls. Provisional flags only."""
import json,csv,argparse,statistics as st
from pathlib import Path
from datetime import datetime,timezone
def instant(s):
    d=datetime.fromisoformat(s.replace('Z','+00:00'))
    if d.tzinfo is None:raise ValueError('Need an offset')
    return d.astimezone(timezone.utc)
def control(events):
    """Keep scope, sector and raw text. Do not propagate a local yellow to the whole track."""
    for e in sorted(events,key=lambda r:instant(r['date'])):
        message=e.get('message') or ''
        category=e.get('category') or ''
        flag=e.get('flag') or ''
        if not flag and category.lower() not in ('safetycar','flag','drs') and not any(w in message.upper() for w in ['SAFETY CAR','RED FLAG','SESSION SUSPENDED','TRACK CLEAR']):continue
        yield {k:e.get(k) for k in ['date','category','scope','sector','flag','driver_number','message']}
def pit_stats(pits,drivers):
    teams={p['driver_number']:p.get('team_name') or 'unknown' for p in drivers}
    for key in ['stop_duration','lane_duration','pit_duration']:
        for group in ['driver','team']:
            buckets={}
            for p in pits:
                v=p.get(key)
                if isinstance(v,(int,float)) and v>0:
                    g=p['driver_number'] if group=='driver' else teams.get(p['driver_number'],'unknown')
                    buckets.setdefault(g,[]).append(v)
            for g,y in sorted(buckets.items(),key=lambda pair:st.median(pair[1])):
                yield dict(source_field=key,group=group,id=g,n=len(y),fastest_s=min(y),median_s=st.median(y),
                    p90_s=round(st.quantiles(y,n=10,method='inclusive')[8],4) if len(y)>=5 else None)
def write(out,rows):
    rows=list(rows)
    if not rows:
        print('No observations:',out.name)
        if out.exists():out.write_text('')
        return
    with out.open('w',newline='',encoding='utf-8') as f:
        w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
def main():
    ap=argparse.ArgumentParser();ap.add_argument('session',type=int);args=ap.parse_args()
    root=Path('local/views/open')/str(args.session)
    def data(name):return json.loads((root/(name+'.json')).read_text(encoding='utf8'))
    write(root/'control_log.csv',control(data('race_control')))
    write(root/'pit_table.csv',pit_stats(data('pit'),data('drivers')))
    laps=data('laps')
    fields=['driver_number','lap_number','date_start','lap_duration','duration_sector_1','duration_sector_2','duration_sector_3','is_pit_out_lap']
    write(root/'sector_times.csv',({k:v.get(k) for k in fields} for v in sorted(laps,key=lambda r:(r['driver_number'],r['lap_number']))))
    changes=[];previous={}
    for e in sorted(data('position'),key=lambda r:instant(r['date'])):
        j=e['driver_number'];new=e.get('position');old=previous.get(j)
        if new is None:continue
        if old and old!=new:changes.append(dict(utc=e['date'],driver_number=j,old=old,new=new,places_gained=old-new,interpretation='order change only'))
        previous[j]=new
    write(root/'changes.csv',changes)
    write(root/'weather.csv',data('weather'))
if __name__=='__main__':main()
