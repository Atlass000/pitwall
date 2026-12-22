"""Uses the official kaggle executable configured by the user. Does not auto-accept terms."""
import argparse,subprocess,csv,io,json,zipfile,hashlib,re
from pathlib import Path
def cli(*args):
    return subprocess.run(['kaggle','datasets',*args],check=True,stdout=subprocess.PIPE,encoding='utf8').stdout
def audit(root):
    entries=[]
    for p in root.rglob('*.zip'):
        with p.open('rb') as handle:digest=hashlib.file_digest(handle,'sha256').hexdigest()
        with zipfile.ZipFile(p) as z:
            for f in z.infolist():
                entries.append(dict(archive=str(p),archive_sha256=digest,name=f.filename,bytes=f.file_size,
                                    crc32=f.CRC,compressed=f.compress_size))
    (root/'files.json').write_text(json.dumps(entries,indent=2))
def main():
    parser=argparse.ArgumentParser()
    parser.add_argument('--approved',help='local text file, one reviewed owner/slug per line')
    parser.add_argument('--pages',type=int,default=3)
    args=parser.parse_args()
    root=Path('local/kaggle');root.mkdir(parents=True,exist_ok=True)
    if args.approved:
        for slug in Path(args.approved).read_text().splitlines():
            slug=slug.strip()
            if not slug or slug.startswith('#'):continue
            if not re.fullmatch(r'[a-zA-Z0-9][\w.-]*/[a-zA-Z0-9][\w.-]*',slug):raise ValueError(slug)
            dest=root/slug
            dest.mkdir(parents=True,exist_ok=True)
            cli('metadata',slug,'-p',str(dest))
            cli('download','-d',slug,'-p',str(dest))
        audit(root);return
    catalog={}
    for query in ['formula 1','formula one','F1 telemetry','F1 lap times','F1 pit stops','F1 tyres','FastF1','F1 weather','F1 strategy','ergast','OpenF1','F1 2026']:
        for page in range(1,args.pages+1):
            output=cli('list','-s',query,'--page',str(page),'--csv')
            lines=output.splitlines()
            h=next((i for i,s in enumerate(lines) if s.startswith('ref,')),None)
            if h is None:
                print('Check CLI output for',query,page,output[:120]);break
            rows=list(csv.DictReader(lines[h:]))
            if not rows:break
            for row in rows:
                item=catalog.setdefault(row['ref'],dict(metadata=row,queries=[]))
                if query not in item['queries']:item['queries'].append(query)
            (root/'catalog.json').write_text(json.dumps(catalog,indent=2))
    print(len(catalog),'unique candidates. Review rights and provenance before --approved.')
if __name__=='__main__':main()
