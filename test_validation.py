import json,tempfile,unittest
from pathlib import Path
import numpy as np
from test_v4 import artificial
from real_weekends import build,plan
from backtest_v4 import backtest
from validation import render

class ValidationPack(unittest.TestCase):
    def test_exercise_never_touches_final_holdout(self):
        quick=plan('data/smoke_plan.csv')
        study=plan('examples/chronological.csv')
        self.assertTrue({e[:2] for e in quick}<={e[:2] for e in study if e[3]==0})
        self.assertEqual([sum(e[-1]==k for e in study) for k in range(3)],[18,8,12])
    def test_roster_order_is_irrelevant(self):
        event=artificial(2022)
        before=build(event)
        event['roster'].reverse()
        after=build(event)
        self.assertEqual(before['codes'],after['codes'])
        np.testing.assert_array_equal(before['x'],after['x'])
    def test_report_generation(self):
        with tempfile.TemporaryDirectory() as td:
            base=Path(td)
            p=base/'test.csv'
            p.write_text('year,round,laps,split\n2021,1,12,train\n2022,1,12,validation\n2023,1,12,test\n2024,1,12,test\n')
            for y in range(2021,2025):
                d=artificial(y)
                d['title']='<script>sample</script>'
                (base/f'{y}_01.json').write_text(json.dumps(d))
            r=backtest(p,1,base,smoke=True)
            out=base/'reports'/r['run']
            html=render(r,out).read_text(encoding='utf8')
            self.assertIn('Software fixture only',html)
            self.assertIn('RankGridGap',html)
            self.assertIn('confidence check',html)
            self.assertNotIn('<script>',html)
            self.assertEqual(len((out/'race_by_race.csv').read_text().splitlines()),3)
if __name__=='__main__':unittest.main()
