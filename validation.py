"""Local Windows launcher. Uses only stdlib until a real-data run is explicitly selected."""
from pathlib import Path
import sys,subprocess,os,json,csv,html,traceback,webbrowser,shutil
from datetime import datetime
ROOT=Path(__file__).resolve().parent
LOCAL=ROOT/'local'
ENV=ROOT/'.validation-env'
PY=ENV/('Scripts/python.exe' if os.name=='nt' else 'bin/python')
OPTIONS={'1':('data/smoke_plan.csv',1,'Practice'),'2':('examples/chronological.csv',12,'Study')}
def render(report,out):
    rows=json.loads((out/'predictions.json').read_text(encoding='utf8'))
    test=[v for v in report['manifest'] if v['split']==2]
    if len(test)!=len(rows):raise ValueError('Test manifest mismatch')
    practice=len(test)<2
    title='Workflow check only' if practice else 'Historical race evaluation'
    if report['source']!='FastF1':title='Software fixture only'
    title+=' / '+', '.join(str(y) for y in sorted({e['year'] for e in test}))
    esc=lambda v:html.escape(str(v))
    def table(labels,values):
        return '<table><thead><tr>'+''.join('<th>'+esc(v)+'</th>' for v in labels)+'</tr></thead><tbody>'+''.join('<tr>'+''.join('<td>'+esc(v)+'</td>' for v in row)+'</tr>' for row in values)+'</tbody></table>'
    content=['<!doctype html><html lang="en"><meta charset="utf-8"><title>Pitwall results</title><style>body{margin:4% auto;max-width:1080px;background:#0d1725;color:#e7edf4;font:16px/1.5 system-ui;padding:18px}h1,h2{color:#bbf384}table{border-collapse:collapse;width:100%;background:#142338;font-variant-numeric:tabular-nums}td,th{border-bottom:1px solid #30415a;text-align:right;padding:9px}td:first-child,th:first-child{text-align:left}p{color:#c3d4ed}strong{color:#ffca77}section{overflow:auto}</style><body><h1>Pitwall / '+title+'</h1>']
    content.append('<p>Run '+esc(report['run'])+' · '+esc(report['source'])+' · '+str(len(test))+' held-out GP(s). Predictions use reconstructed lap times, not original feed receipt times.</p>')
    if practice:content.append('<strong>One held-out race can only check that the pipeline runs. Do not use these numbers to select a model.</strong>')
    content.append('<h2>Did the models beat a simple forecast?</h2><p>Lower log loss and Brier are better. Compare against RankGridGap, a model using only running order, time gap and starting grid. Negative differences favour the candidate. Each GP counts equally.</p>')
    ms=report['metrics']; stats=[]
    for key,s in sorted(ms.items(),key=lambda z:z[1]['nll']):
        v=s['vs_simple']
        band='—' if practice or key=='RankGridGap' else f"{v['lower']:+.3f} to {v['upper']:+.3f}"
        stats.append([key,f"{s['nll']:.3f}",f"{s['brier']:.3f}",f"{s['top1']:.1%}",f"{v['mean']:+.3f}",band])
    content.append('<section>'+table(['Model','Log loss','Brier','Top pick','Δ loss','95% paired interval'],stats)+'</section>')
    content.append('<p>Top pick measures the share of pre-finish snapshots where the favourite eventually won. The interval resamples entire races. Wide intervals and intervals spanning zero mean the evidence is inconclusive.</p>')
    content.append('<h2>Early versus late race</h2><section>'+table(['Log loss','First quarter','Second','Third','Last quarter'],[[k,*[f'{v:.3f}' for v in s['stages']]] for k,s in ms.items()])+'</section>')
    details=[];bins=[[0,0.,0.] for _ in range(5)]
    with (out/'race_by_race.csv').open('w',newline='',encoding='utf8') as f:
        writer=csv.writer(f);writer.writerow(['year','round','event','winner','coverage',*ms])
        for j,(event,race) in enumerate(zip(test,rows)):
            writer.writerow([event['year'],event['round'],event['title'],race['winner'],event['coverage'],*[m['by_race'][j] for m in ms.values()]])
            details.append([f"{event['year']} R{event['round']}",event['title'],race['winner'],f"{event['coverage']:.0%}",*[f"{ms[k]['by_race'][j]:.3f}" for k in ['RankGridGap','GRU','Transformer']]])
            for probabilities in race['predictions']['GRU']:
                prob=max(probabilities);i=probabilities.index(prob);bucket=bins[min(4,int(prob*5))]
                bucket[0]+=1;bucket[1]+=prob;bucket[2]+=int(race['codes'][i]==race['winner'])
    content.append('<h2>Held-out events</h2><section>'+table(['Round','Event','Winner','Coverage','Simple','GRU','Transformer'],details)+'</section>')
    content.append('<h2>GRU confidence check</h2><section>'+table(['Top probability','Snapshots','Mean forecast','Observed wins'],[[f'{i*20}–{i*20+20}%',n,f'{s/n:.1%}',f'{w/n:.1%}'] for i,(n,s,w) in enumerate(bins) if n])+'</section>')
    content.append('<p>Snapshots within the same GP are correlated. Small bins are unstable. Match the winners against official classifications and investigate gaps or corrected timestamps before sharing conclusions.</p></body></html>')
    target=out/'RESULTS.html';target.write_text(''.join(content),encoding='utf8')
    return target

def ensure_environment():
    if not PY.exists():
        if not (3,10)<=sys.version_info[:2]<=(3,13):raise RuntimeError('Use Python 3.12 or 3.13 for this launcher.')
        subprocess.run([sys.executable,'-m','venv',str(ENV)],check=True)
    check=subprocess.run([str(PY),'-c','import numpy,pandas,fastf1;assert fastf1.__version__.split(".")[0]=="3"'],capture_output=True)
    if check.returncode:
        print('Installing NumPy, pandas and FastF1 in .validation-env ...',flush=True)
        subprocess.run([str(PY),'-m','pip','install','-r','requirements-validation.txt'],check=True)

def worker(mode):
    from real_weekends import ROOT as base
    from backtest_v4 import backtest
    path,epochs,label=OPTIONS[mode]
    report=backtest(Path(path),epochs)
    out=base/'reports'/report['run']
    target=render(report,out)
    packages=subprocess.check_output([sys.executable,'-m','pip','list','--format=json'],text=True)
    (out/'packages.json').write_text(packages,encoding='utf8')
    print('Results saved:',target.resolve(),flush=True)
    if os.name=='nt':webbrowser.open(target.resolve().as_uri())
def main():
    os.chdir(ROOT)
    if len(sys.argv)==3 and sys.argv[1]=='--worker':
        worker(sys.argv[2]);return
    print('PITWALL | Historical validation')
    print('1. Four 2022 races. Workflow check only. Start here.')
    print('2. 38 candidate races. 18 training, 8 validation and 12 held out.')
    print('3. 2025 and 2026. Download FastF1 races and score each season separately.')
    print('4. 2025 and 2026. Quick Jolpica results and championship standings only.')
    print('5. Check all dashboard tabs offline in Edge or Chrome at two screen widths.')
    print('Options 1-4 require internet for downloads. Options 1-3 install missing dependencies.')
    print('Press Enter to cancel.')
    mode=input('Choose 1, 2, 3, 4 or 5 > ').strip()
    if mode=='5':
        from check_browser import main as browser_check
        browser_check()
        return
    if mode not in (*OPTIONS,'3','4'):return
    if mode in OPTIONS:
        commands=[('real_weekends.py',OPTIONS[mode][0]),('validation.py','--worker',mode)]
    else:
        commands=[('season_update.py',)] if mode=='3' else [('season_results.py',)]
    LOCAL.mkdir(exist_ok=True)
    log=LOCAL/('validation-'+datetime.now().strftime('%Y%m%d-%H%M%S')+'.log')
    print('Free disk space: %.1f GiB'%(shutil.disk_usage(ROOT).free/2**30))
    print('Log:',log,flush=True)
    with log.open('w',encoding='utf8') as f:
        try:
            if mode!='4':ensure_environment()
            executable=sys.executable if mode=='4' else str(PY)
            for args in commands:
                with subprocess.Popen([executable,'-u',*args],stdout=subprocess.PIPE,stderr=subprocess.STDOUT,
                        text=True,encoding='utf8',errors='replace',env={**os.environ,'PYTHONUTF8':'1'}) as proc:
                    for line in proc.stdout:
                        print(line,end='');f.write(line);f.flush()
                    if proc.wait():raise RuntimeError('Stopped during '+args[0]+'. See the message above.')
        except Exception as e:
            traceback.print_exc(file=f)
            print('Validation incomplete:',e)
            print('Check internet, disk space, Python and the failed race. Cached completed events are retained.')
            print('No synthetic results have been substituted. Log:',log)
            raise SystemExit(1)
if __name__=='__main__':main()
