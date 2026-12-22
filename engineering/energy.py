"""Illustrative MGU-K balance on a prescribed speed trace, SI units."""
import math,csv,json
from pathlib import Path
ROOT=Path(__file__).parent
CAP=4e6; M=800.; DT=.1; ETA_C=.86;ETA_D=.91
LOW=.12*CAP; HIGH=.92*CAP; START=.60*CAP
def speed_trace():
    v=[42.]
    for target,seconds in [(84,8),(32,3),(62,6),(27,2.5),(76,9),(44,2),(85,9),(30,3),(59,5),(39,2),(79,8),(24,3),(60,6),(35,2),(78,9),(42,2.5)]:
        v0=v[-1];n=round(seconds/DT)
        v.extend(v0+(target-v0)*k/n for k in range(1,n+1))
    return v
def simulate(fraction):
    speed=speed_trace();e=START;distance=0;out=[]
    for i,(v,u) in enumerate(zip(speed,speed[1:])):
        mid=(v+u)/2; ds=mid*DT;distance+=ds
        dk=.5*M*(u*u-v*v)
        resistance=(.5*1.2*1.0*mid**2+.015*M*9.81)*ds
        wheel=dk+resistance
        braking=max(0,-wheel)
        harvest=min(.6*braking,200e3*DT,max(0,HIGH-e)/ETA_C)
        charge=harvest*ETA_C
        deploy=min(fraction*max(0,wheel),220e3*DT,max(0,e-LOW)*ETA_D)
        draw=deploy/ETA_D
        e+=charge-draw
        out.append(dict(time_s=round((i+1)*DT,3),distance_m=distance,speed_ms=u,delta_K_J=dk,
            road_loss_J=resistance,brake_J=braking,friction_J=braking-harvest,charge_J=charge,
            draw_J=draw,assist_J=deploy,remaining_traction_J=max(0,wheel)-deploy,
            soc_pct=100*e/CAP,net_battery_kW=(charge-draw)/DT/1000))
    return out
def summary(rows):
    d={k:round(sum(r[k] for r in rows)/1e6,6) for k in ['charge_J','draw_J','assist_J','brake_J','friction_J','road_loss_J','remaining_traction_J']}
    return dict(distance_m=round(rows[-1]['distance_m'],1),duration_s=rows[-1]['time_s'],end_soc_pct=rows[-1]['soc_pct'],totals_MJ={k[:-2]:v for k,v in d.items()})
def savecsv(file,rows):
    with (ROOT/file).open('w',newline='') as f:
        w=csv.DictWriter(f,list(rows[0]));w.writeheader();w.writerows(rows)
def main():
    sweep=[]
    for step in range(101):
        rows=simulate(step/100);s=summary(rows)
        sweep.append(dict(fraction=step/100,assist_MJ=s['totals_MJ']['assist'],end_soc_pct=s['end_soc_pct']))
    best=max((r for r in sweep if r['end_soc_pct']>=60-1e-7),key=lambda r:r['assist_MJ'])
    rows=simulate(best['fraction'])
    savecsv('energy_sweep.csv',sweep);savecsv('energy_lap.csv',rows)
    report=dict(best=best,**summary(rows))
    (ROOT/'energy_summary.json').write_text(json.dumps(report,indent=2))
    print(report)
    panels=[('speed_ms','Speed (m/s)',0,95),('soc_pct','State of charge (%)',0,100),('net_battery_kW','Battery kW  (+ charge)',-260,200)]
    with (ROOT/'battery.svg').open('w',encoding='utf-8') as f:
        f.write('<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1040 660" font-family="Arial" fill="#dde9fa"><rect width="1040" height="660" fill="#0b1623"/><text x="60" y="35" font-size="22">Energy lab  /  synthetic lap  ·  illustrative limits</text>')
        for j,(k,title,lo,hi) in enumerate(panels):
            top=82+j*185
            f.write(f'<text x="70" y="{top-12}" font-size="15">{title}</text>')
            for value in [lo,0 if lo<0 else hi/2,hi]:
                y=top+135*(hi-value)/(hi-lo)
                f.write(f'<path stroke="#324359" d="M70 {y}h930"/><text x="60" y="{y+4}" text-anchor="end" font-size="12">{value:g}</text>')
            pts=' '.join(f'{70+930*i/(len(rows)-1):.2f},{top+135*(hi-r[k])/(hi-lo):.2f}' for i,r in enumerate(rows))
            f.write(f'<polyline fill="none" stroke="{["#6edafa","#bdec77","#ffa851"][j]}" stroke-width="2" points="{pts}"/>')
        for i in range(6):f.write(f'<text x="{70+186*i}" y="615" text-anchor="middle">{rows[-1]["time_s"]*i/5:.1f}</text>')
        f.write('<text x="530" y="646" text-anchor="middle">Time (s)</text></svg>')
if __name__=='__main__':main()
