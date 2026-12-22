"""Run local browser checks using a temporary copy of the dashboard and a fresh profile."""
from pathlib import Path
from datetime import datetime, timezone
import json
import os
import re
import html
import shutil
import subprocess
import tempfile

ROOT = Path(__file__).resolve().parent

CHECKS = r"""
(function(){
 const id=s=>document.getElementById(s);
 const result={width:innerWidth,height:innerHeight,browser:navigator.userAgent,tabs:[],errors:window.qaErrors};
 const check=(ok,why)=>{if(!ok)result.errors.push(why)};
 try {
    check(id('tabs').querySelectorAll('button').length===21,'Tab count');
    id('seek').value=11;
    id('seek').dispatchEvent(new Event('input',{bubbles:true}));
    check(id('lap').textContent.includes('11 / 44'),'Seek');
    id('next').click();
    check(id('lap').textContent.includes('12 / 44'),'Next lap');
    id('prev').click();
    check(id('lap').textContent.includes('11 / 44'),'Previous lap');
    id('a').selectedIndex=7;
    id('a').dispatchEvent(new Event('change',{bubbles:true}));
    check(id('a').selectedIndex===7,'Driver change');
    for(let k=0;k<21;k++){
      const button=document.querySelector('[data-tab="'+k+'"]');
      const name=button.textContent;
      button.click();
      const pane=id('view'), rect=pane.getBoundingClientRect();
      const active=document.querySelector('#tabs button.on');
      const tabBox=active.getBoundingClientRect();
      if(k===0){
        const tower=pane.querySelector('.card');
        check(tower.scrollWidth<=tower.clientWidth+1,'Timing tower column overflow');
      }
      check(active.dataset.tab===String(k),name+' activation');
      check(tabBox.left>=-1&&tabBox.right<=innerWidth+1,name+' active tab visibility');
      check(rect.height>20&&rect.width>200&&pane.querySelector('.card'),name+' content');
      check(document.documentElement.scrollWidth<=document.documentElement.clientWidth+1,name+' page overflow');
      check(!/NaN|undefined|Infinity/.test(pane.innerText),name+' invalid number');
      result.tabs.push({name,cards:pane.querySelectorAll('.card').length});
    }
    check(id('view').innerText.includes('38-race evaluation plan')&&id('view').innerText.includes('unverified'),'Study status');
    check(id('realReport').type==='file'&&id('realFrames').type==='file','Report and race file controls');
    id('view').querySelector('summary').click();
    check(id('view').querySelector('details').open,'Study rounds');
    document.querySelector('[data-tab="0"]').click();
    check(id('view').querySelector('svg').getBoundingClientRect().width>100,'Win probability chart');
 } catch(e) {result.errors.push(String(e))}
 const out=document.createElement('pre');
 out.id='pitwall-qa-result';out.textContent=JSON.stringify(result);
 document.body.append(out);
})();
"""


def find_browser():
    for name in ('msedge','google-chrome','chromium','chrome'):
        candidate = shutil.which(name)
        if candidate:
            return candidate
    for app in ('Microsoft/Edge/Application/msedge.exe','Google/Chrome/Application/chrome.exe'):
        for env in ('ProgramFiles(x86)','ProgramFiles','LOCALAPPDATA'):
            if os.getenv(env) and (Path(os.environ[env])/app).is_file():
                return str(Path(os.environ[env])/app)
    raise SystemExit('Install Microsoft Edge or Chrome to run the browser check.')


def run(browser, width, height):
    source = (ROOT/'Dashboard.html').read_text(encoding='utf8')
    start = '<script>window.qaErrors=[];window.addEventListener("error",e=>window.qaErrors.push(e.message||"Asset failed"),true)</script>'
    source = source.replace('<main>',start+'<main>',1).replace('</html>','<script>'+CHECKS+'</script></html>')
    (ROOT/'local').mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=ROOT.parent if os.access(ROOT.parent,os.W_OK) else ROOT,prefix='qa',ignore_cleanup_errors=True) as temp:
        with tempfile.NamedTemporaryFile(dir=ROOT, suffix='.html',delete=False,mode='w',encoding='utf8') as f:
            f.write(source)
            page = Path(f.name)
        try:
            command = [browser,'--headless','--disable-gpu','--no-first-run','--no-default-browser-check',
                       '--disable-background-networking','--user-data-dir='+str(temp),
                       f'--window-size={width},{height}','--dump-dom',page.as_uri()]
            proc = subprocess.run(command, capture_output=True, timeout=40,
                                  creationflags=getattr(subprocess,'CREATE_NO_WINDOW',0))
            content = proc.stdout.decode('utf8','replace')
            log = proc.stderr.decode('utf8','replace')
        finally:
            page.unlink(missing_ok=True)
    match = re.search(r'<pre id="pitwall-qa-result">(.*?)</pre>',content,re.S)
    if proc.returncode or not match or not match.group(1):
        raise RuntimeError(f'Browser failed to return a report. Exit {proc.returncode}. '+log[-450:])
    data = json.loads(html.unescape(match.group(1)))
    if (data['width'] < 550) != (width < 550):
        data['errors'].append('Browser viewport missed the requested layout breakpoint')
    return data


def main():
    browser = find_browser()
    results = []
    for w,h in [(1440,960),(390,844)]:
        result = run(browser,w,h)
        results.append(result)
        print(result['width'],'px',len(result['tabs']),'tabs checked',result['errors'] or 'OK')
    output = ROOT/'local/browser-check.json'
    output.parent.mkdir(exist_ok=True)
    output.write_text(json.dumps(dict(utc=datetime.now(timezone.utc).isoformat(),checks=results),indent=2),encoding='utf8')
    print(output)
    if any(r['errors'] for r in results):
        raise SystemExit('Dashboard checks found issues. See the JSON report.')


if __name__ == '__main__':
    main()
