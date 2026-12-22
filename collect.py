"""Networked acquisition only. Intended for permitted historical use."""
import argparse,datetime as dt,hashlib,json,time,urllib.request,urllib.parse,urllib.error
from pathlib import Path
BASE=Path('local/raw')
ROOT={'open':'https://api.openf1.org/v1/','jol':'https://api.jolpi.ca/ergast/f1/'}

def fetch(source,path,params=None,refresh=False):
    url=ROOT[source]+path+('?' + urllib.parse.urlencode(params,safe='<>') if params else '')
    tag=hashlib.sha256(url.encode()).hexdigest()
    folder=BASE/source/tag
    folder.mkdir(parents=True,exist_ok=True)
    if not refresh and (folder/'latest.json').exists():
        item=json.loads((folder/'latest.json').read_text())
        raw=(folder/(item['sha256']+'.json')).read_bytes()
        if hashlib.sha256(raw).hexdigest()!=item['sha256']:raise ValueError('Bad cache hash')
        return json.loads(raw)
    for attempt in range(5):
        time.sleep(2 if source=='open' else 1.3)
        try:
            req=urllib.request.Request(url,headers={'User-Agent':'Pitwall-academic/0.1','Accept':'application/json'})
            with urllib.request.urlopen(req,timeout=75) as res:raw=res.read()
            data=json.loads(raw)
            if source=='open' and not isinstance(data,list):raise ValueError('Unexpected OpenF1 response')
            if source=='jol' and 'MRData' not in data:raise ValueError('Unexpected Jolpica response')
            digest=hashlib.sha256(raw).hexdigest()
            record=dict(url=url,sha256=digest,bytes=len(raw),retrieved_utc=dt.datetime.now(dt.timezone.utc).isoformat())
            (folder/(digest+'.json')).write_bytes(raw)
            with (folder/'history.jsonl').open('a') as f:f.write(json.dumps(record)+'\n')
            (folder/'latest.json').write_text(json.dumps(record,indent=2))
            return data
        except urllib.error.HTTPError as e:
            if e.code not in [429,500,502,503,504] or attempt==4:raise
            retry=e.headers.get('Retry-After','')
            time.sleep(max(float(retry) if retry.isdigit() else 60,2**attempt))
        except (TimeoutError,urllib.error.URLError):
            if attempt==4:raise
            time.sleep(2**attempt)

def jol(path,refresh=False):
    offset=0
    while True:
        m=fetch('jol',path,{'limit':100,'offset':offset},refresh)['MRData']
        if int(m['offset'])!=offset or int(m['limit'])<=0:raise ValueError('Pagination stalled')
        yield m
        offset+=int(m['limit'])
        if offset>=int(m['total']):return

def snapshot(where,data):
    p=Path('local/views')/where
    p.parent.mkdir(parents=True,exist_ok=True)
    p.write_text(json.dumps(data,ensure_ascii=False),encoding='utf8')
    print(p,len(data),'records or pages')

def main():
    ap=argparse.ArgumentParser()
    ap.add_argument('mode',choices=['season','weekend','sessions','open','car'])
    ap.add_argument('key',type=int,help='Season year or OpenF1 session key')
    ap.add_argument('--round',type=int)
    ap.add_argument('--driver',type=int)
    ap.add_argument('--start',help='ISO UTC e.g. 2024-03-02T15:00:00Z')
    ap.add_argument('--minutes',type=int,default=5,choices=range(1,16))
    ap.add_argument('--refresh',action='store_true')
    a=ap.parse_args()
    if a.mode in ['season','weekend']:
        prefix=str(a.key)
        if a.mode=='weekend':
            if not a.round:ap.error('need --round')
            prefix+='/'+str(a.round)
            endpoints=['results','qualifying','sprint','laps','pitstops','driverstandings','constructorstandings']
        else:endpoints=['','results','qualifying','sprint','driverstandings','constructorstandings']
        for end in endpoints:
            path=prefix+('/'+end if end else '')+'/'
            snapshot('jol/'+prefix+'/'+(end or 'calendar')+'.json',list(jol(path,a.refresh)))
        return
    params={'session_key':a.key}
    endpoints=['drivers','laps','stints','pit','weather','race_control','position','intervals']
    if a.mode=='sessions':
        endpoints=['sessions'];params={'year':a.key}
    if a.mode=='car':
        if a.driver is None or not a.start:ap.error('need --driver and --start')
        start=dt.datetime.fromisoformat(a.start.replace('Z','+00:00'))
        if start.utcoffset()!=dt.timedelta():ap.error('use UTC')
        end=start+dt.timedelta(minutes=a.minutes)
        params.update({'driver_number':a.driver,'date>':start.isoformat().replace('+00:00','Z'),'date<':end.isoformat().replace('+00:00','Z')})
        # Provider filter syntax uses literal operators: date>=... and date<=...
        endpoints=['car_data','location']
    for name in endpoints:
        data=fetch('open',name,params,a.refresh)
        suffix=('_'+str(a.driver)+'_'+start.strftime('%Y%m%dT%H%M%SZ')+'_'+str(a.minutes)) if a.mode=='car' else ''
        snapshot('open/'+str(a.key)+'/'+name+suffix+'.json',data)
        if name=='sessions':
            for r in data:print(r.get('session_key'),r.get('country_name'),r.get('session_name'),r.get('date_start'))
if __name__=='__main__':main()
