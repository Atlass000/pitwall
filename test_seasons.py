import json
import tempfile
import unittest
from datetime import date
from pathlib import Path
import numpy as np

import season_update as su
import season_results as sr
from test_v4 import artificial
from real_weekends import build, anchors, plan
from backtest_v4 import backtest


def field(year, n):
    e = artificial(year)
    for i in range(6, n):
        code = f'C{i:02}'
        e['roster'].append(dict(code=code,grid=i+1,team=f'T{i//2}'))
        e['laps'].extend([dict(r,code=code,end=r['end']+i*1.2)
                          for r in e['laps'] if r['code']=='AAA'])
    return e


class SeasonTests(unittest.TestCase):
    def test_calendar_uses_provider_rounds_and_dates(self):
        records = [dict(RoundNumber=i,EventDate=d,EventName='GP',Location='Melbourne')
                   for i,d in [(0,'2026-01-01'),(2,'2026-03-01'),(8,'2026-06-01'),(9,'NaT')]]
        rows = list(su.calendar(2026, records, date(2026,6,1)))
        self.assertEqual([(r['round'], r['status']) for r in rows],
                         [(2, 'pending'), (8, 'skipped'), (9, 'skipped')])
        self.assertEqual(rows[0]['nominal'],58)
        with self.assertRaises(ValueError):
            list(su.calendar(2026,records+records,date(2027,1,1)))

    def test_plans(self):
        rows = [dict(year=y,round=i,laps=12,status=s) for y in sr.YEARS
                for i,s in [(1,'eligible'),(2,'excluded'),(3,'skipped')]]
        with tempfile.TemporaryDirectory() as t:
            for year in sr.YEARS:
                p = Path(t)/f'{year}.csv'
                self.assertEqual(su.write_plan(p,year,rows),1)
                events = plan(p)
                self.assertEqual([e for e in events if e[3]==2],[(year,1,12,2)])
                self.assertEqual({e[0] for e in events if e[3]<2},{2022,2023})
                self.assertEqual(len(events),27)

    def test_short_race_and_wrong_source(self):
        e = field(2026,22)
        row = dict(year=2026,round=1,event='Artificial',nominal=14)
        with self.assertRaisesRegex(ValueError,'identity'):
            su.prepare(e,row)
        # Mock only the provider response in memory. No provider-labelled test files.
        with self.assertRaisesRegex(ValueError,'classified'):
            su.prepare(dict(e,origin='FastF1'),row)
        prepared = su.prepare(dict(e,origin='FastF1',classified_laps=12),row)
        self.assertEqual(row['drivers'],22)
        self.assertEqual(prepared['scheduled'],12)
        self.assertAlmostEqual(build(prepared)['x'][-1,0,2],11/14)
        self.assertEqual(anchors(prepared)['frames'][-1]['finish'],14)
        with self.assertRaisesRegex(ValueError,'pre-race'):
            su.prepare(dict(e,origin='FastF1'),dict(row,nominal=None))

    def test_both_fields_end_to_end(self):
        with tempfile.TemporaryDirectory() as t:
            root = Path(t)
            for y,n in [(2022,20),(2023,20),(2025,20),(2026,22)]:
                (root/f'{y}_01.json').write_text(json.dumps(field(y,n)))
            results = {}
            for year in sr.YEARS:
                path = root/f'{year}.csv'
                path.write_text(f'year,round,laps,split\n2022,1,12,train\n2023,1,12,validation\n{year},1,12,test\n')
                r = backtest(path,1,root,smoke=True)
                results[year] = r
                out = root/'reports'/r['run']
                su.render(r,out)
                race = json.loads((out/'predictions.json').read_text())[0]
                for p in race['predictions'].values():
                    self.assertEqual(len(p[0]),20 if year==2025 else 22)
                    np.testing.assert_allclose(np.sum(p,axis=1),1,atol=1e-6)
            self.assertEqual(results[2025]['settings'],results[2026]['settings'])
            self.assertNotEqual(results[2025]['run'],results[2026]['run'])

    def test_jolpica(self):
        race = dict(season='2026',round='3',raceName='Test GP',
                    Results=[dict(position='1',Driver={'code':'AAA'},Constructor={'name':'Test'},laps='50')])
        page = {'RaceTable':{'Races':[race]}}
        self.assertEqual(sr.unpack(2026,'results',[page,page]),[(3,'Test GP','AAA','Test','50')])
        with self.assertRaises(ValueError):
            sr.unpack(2025,'results',[page])
        for entity in ('Driver','Constructor'):
            item = {'position':'1','points':'23','wins':'1',entity:{'name':'T','givenName':'A','familyName':'B'}}
            page = {'StandingsTable':{'StandingsLists':[{'season':'2026','round':'3',entity+'Standings':[item]}]}}
            self.assertEqual(sr.unpack(2026,entity.lower()+'standings',[page])[0][2:],('23','1','3'))

    def test_exclusion_summary(self):
        with tempfile.TemporaryDirectory() as t:
            row = next(su.calendar(2026,[dict(RoundNumber=3,EventDate='2026-01-01',
                       EventName='<script>',Location='Unknown')],date(2027,1,1)))
            row.update(status='excluded',reason='Missing classification')
            page = su.coverage_page(Path(t),[row],{},['2025 unavailable']).read_text(encoding='utf8')
            self.assertIn('2026 / 0 of 1 scored',page)
            self.assertNotIn('<script>',page)
            self.assertIn('Missing classification',page)
            self.assertIn('2025 unavailable',page)


if __name__ == '__main__':
    unittest.main()
