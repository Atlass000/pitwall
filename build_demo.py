import json
from pathlib import Path
import numpy as np
from model import train,FEATURES
from simulate import CODES,TEAMS,LAPS,race,championship

def main():
    data=[race(i)[0] for i in range(106)]
    net,temp,metrics=train(data[:72],data[72:86],data[86:])
    (x,winner,_),frames=race(900)
    p,q=net.predict(x,temp)
    for k,f in enumerate(frames):
        for j,r in enumerate(f['rows']):
            r['win']=float(p[k,j]) if k<LAPS-1 else float(j==winner)
            r['next']=float(q[k,j]) if k<LAPS-1 else None
    pts=championship(frames)
    root=Path(__file__).parent
    report=dict(training_races=72,validation_races=14,test_races=20,simulation_only=True,
          temperature=temp,features=FEATURES,metrics=metrics)
    (root/'data').mkdir(exist_ok=True)
    (root/'data'/'metrics.json').write_text(json.dumps(report,indent=2))
    np.savez(root/'data'/'demo_weights.npz',**net.w,temperature=temp)
    payload=dict(codes=CODES,teams=TEAMS,points=pts,frames=frames,report=report)
    (root/'data'/'replay.js').write_text('const RACE='+json.dumps(payload,separators=(',',':'),allow_nan=False)+';')
    print(json.dumps(report,indent=2))

if __name__=='__main__':main()
