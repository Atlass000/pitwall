"""Standalone offline facts exercise. Does not train a lap model."""
from pathlib import Path
from collections import Counter
import csv,json
def main():
    out=Path('data')
    with (out/'grand_prix_winners.csv').open('w',newline='') as f,(out/'season_summary.csv').open('w',newline='') as g:
        w=csv.writer(f);s=csv.writer(g)
        w.writerow(['year','round','winner_code','status'])
        s.writerow(['year','grands_prix','wdc','wcc','different_winners','wdc_wins','win_concentration_hhi'])
        for line in (out/'winners_source.txt').read_text().splitlines():
            if line.startswith('#') or not line.strip():continue
            year,wdc,wcc,series=line.split('|')
            a=series.split();counts=Counter(a)
            src=Path('local/views/jol')/year/'results.json'
            actual={}
            if src.exists():
                for page in json.loads(src.read_text(encoding='utf8')):
                    for event in page['RaceTable']['Races']:
                        for r in event['Results']:
                            if r['position']=='1':actual[int(event['round'])]=r['Driver']['code']
                if len(actual)!=len(a):print(year,'COUNT MISMATCH',len(actual),len(a))
            for k,c in enumerate(a,1):
                flag='unverified' if k not in actual else 'matched' if c==actual[k] else 'MISMATCH'
                if flag=='MISMATCH':print(year,k,c,actual[k])
                w.writerow([year,k,c,flag])
            s.writerow([year,len(a),wdc,wcc,len(counts),counts[wdc],round(sum((v/len(a))**2 for v in counts.values()),5)])
if __name__=='__main__':main()
