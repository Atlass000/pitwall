"""Export a local OpenF1 session or FastF1 comparison for the browser's archive view."""
from pathlib import Path
import json,csv,argparse
from open_analysis import control,instant
def pack(root):
    def read(n):
        p=root/(n+'.json')
        return json.loads(p.read_text(encoding='utf8')) if p.exists() else []
    drivers={d['driver_number']:d.get('name_acronym') or str(d['driver_number']) for d in read('drivers')}
    grouped={}
    for r in read('laps'):
        j=r['driver_number']
        a=grouped.setdefault(j,dict(code=drivers.get(j,str(j)),laps=[]))
        a['laps'].append([r.get(k) for k in ['lap_number','lap_duration','duration_sector_1','duration_sector_2','duration_sector_3']])
    if not grouped:raise ValueError('No laps')
    for a in grouped.values():a['laps'].sort(key=lambda r:r[0])
    weather=sorted(read('weather'),key=lambda r:instant(r['date']))
    return dict(version=1,source='OpenF1',title='Session '+root.name,drivers=list(grouped.values()),
                control=list(control(read('race_control'))),weather=weather)
def traces(root):
    def read(p):
        with p.open(encoding='utf-8-sig',newline='') as f:return list(csv.DictReader(f))
    drivers=[]
    for row in read(root/'fingerprints.csv'):
        code=row['driver']
        if not code.isalpha() or len(code)!=3:raise ValueError('Invalid driver')
        records=read(root/(code+'.csv'))
        channels={k:[float(r[k]) for r in records] for k in ['speed_kmh','throttle_pct','gear','brake','elapsed_s']}
        drivers.append(dict(code=code,lap=int(row['lap']),seconds=float(row['lap_seconds']),channels=channels))
    return dict(version=1,source='FastF1',title=' / '.join(root.parts[-3:]),drivers=drivers)
def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('source',choices=['open','fast'])
    ap.add_argument('path',help='OpenF1 session key or FastF1 comparison directory')
    a=ap.parse_args()
    if a.source=='open':
        root=Path('local/views/open')/str(int(a.path));obj=pack(root)
    else:
        root=Path(a.path);obj=traces(root)
    p=root/'archive.json'
    p.write_text(json.dumps(obj,allow_nan=False,ensure_ascii=False),encoding='utf8')
    print(p)
if __name__=='__main__':main()
