"""Optional online FastF1 practice, qualifying and race analysis."""
import argparse
from pathlib import Path
import numpy as np

def get(session,code):
    laps=session.laps.pick_drivers(code)
    laps=laps[laps.IsAccurate.fillna(False)&~laps.Deleted.fillna(False)&laps.PitInTime.isna()&laps.PitOutTime.isna()]
    if laps.empty:raise ValueError('No clean laps for '+code)
    lap=laps.pick_fastest()
    if lap is None:raise ValueError('No timed lap')
    tel=lap.get_car_data().add_distance().dropna(subset=['Distance','Speed','Throttle','Brake'])
    d=tel.Distance.to_numpy(float)
    if len(d)<30 or d[-1]<=d[0] or np.any(np.diff(d)<0):raise ValueError('Check distance')
    z=(d-d[0])/(d[-1]-d[0])
    axis=np.linspace(0,1,501)
    idx=np.maximum(0,np.searchsorted(z,axis,side='right')-1)
    speed=np.interp(axis,z,tel.Speed)
    throttle=np.interp(axis,z,tel.Throttle)
    brake=tel.Brake.to_numpy(bool)[idx].astype(int)
    gear=tel.nGear.to_numpy()[idx]
    dt=tel.Time.dt.total_seconds().to_numpy()
    if np.any(np.diff(dt)<0) or np.diff(dt).max()>1:raise ValueError('Irregular time or telemetry dropout')
    time=np.interp(axis,z,dt-dt[0])
    return dict(distance_fraction=axis,speed_kmh=speed,throttle_pct=throttle,brake=brake,
                gear=gear,elapsed_s=time),dict(driver=code,lap=int(lap.LapNumber),
                lap_seconds=lap.LapTime.total_seconds(),braking_distance_share=brake.mean(),
                throttle95_share=(throttle>=95).mean(),peak_kmh=speed.max(),
                coast_share=((brake==0)&(throttle<5)).mean(),shifts=int(np.count_nonzero(np.diff(gear))))

def main():
    import fastf1,pandas as pd,matplotlib.pyplot as plt
    ap=argparse.ArgumentParser()
    ap.add_argument('year',type=int);ap.add_argument('round',type=int)
    ap.add_argument('session',choices=['FP1','FP2','FP3','SQ','S','Q','R'])
    ap.add_argument('drivers',nargs='+')
    a=ap.parse_args()
    if not all(c.isalpha() and len(c)==3 for c in a.drivers):ap.error('Use 3-letter driver codes')
    out=Path('local/telemetry')/str(a.year)/str(a.round)/a.session
    out.mkdir(parents=True,exist_ok=True)
    cache=Path('local/fastf1');cache.mkdir(exist_ok=True)
    fastf1.Cache.enable_cache(str(cache))
    s=fastf1.get_session(a.year,a.round,a.session);s.load()
    s.laps.to_parquet(out/'laps.parquet',index=False)
    s.weather_data.to_csv(out/'weather.csv',index=False)
    s.race_control_messages.to_csv(out/'control.csv',index=False)
    fig,axes=plt.subplots(5,1,sharex=True,figsize=(12,10),layout='constrained')
    details=[]; ref=None
    for c in a.drivers:
        tel,summary=get(s,c)
        details.append(summary)
        pd.DataFrame(tel).to_csv(out/(c+'.csv'),index=False)
        if ref is None:ref=tel['elapsed_s']
        for ax,key in zip(axes,['speed_kmh','throttle_pct','brake','gear','elapsed_s']):
            y=tel[key] if key!='elapsed_s' else tel[key]-ref
            ax.plot(tel['distance_fraction']*100,y,label=c,drawstyle='steps-post' if key in ['brake','gear'] else 'default')
            ax.set_ylabel(key if key!='elapsed_s' else 'delta s');ax.grid(alpha=.2)
    axes[0].legend();axes[-1].set_xlabel('Normalized distance (%)')
    fig.suptitle(f'{a.year} R{a.round} {a.session} · best eligible lap')
    fig.savefig(out/'comparison.png',dpi=155);pd.DataFrame(details).to_csv(out/'fingerprints.csv',index=False)
if __name__=='__main__':main()
