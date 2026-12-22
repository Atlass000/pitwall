import unittest,json,csv
from collections import Counter
from pathlib import Path
import numpy as np
from model import FieldGRU,FEATURES
from simulate import race
from engineering import wings,energy
import historical
from unittest.mock import patch
class Lab(unittest.TestCase):
    def test_gradient(self):
        rng=np.random.default_rng(2);net=FieldGRU(4)
        x=rng.normal(size=(5,4,len(FEATURES)))
        y=(rng.random((5,4))<.4).astype(float);y[3,1]=np.nan
        _,g=net.gradients(x,1,y)
        for key,w in net.w.items():
            for ix in [(0,0),(-1,-1),(2,1)]:
                before=w[ix];eps=1e-5
                w[ix]=before+eps;left=net.gradients(x,1,y)[0]
                w[ix]=before-eps;right=net.gradients(x,1,y)[0]
                w[ix]=before
                self.assertAlmostEqual((left-right)/(2*eps),g[key][ix],places=7)
    def test_replay(self):
        payload=json.loads(Path('data/replay.js').read_text().split('=',1)[1].rstrip(';\n'))
        for f in payload['frames']:
            self.assertAlmostEqual(sum(r['win'] for r in f['rows']),1)
            for key in ('wdc','wcc'):self.assertAlmostEqual(sum(f[key]),1)
            self.assertEqual(sorted(r['rank'] for r in f['rows']),list(range(1,21)))
            for r in f['rows']:
                self.assertAlmostEqual(sum(r['sectors']),r['time'],delta=.0021)
                if f['lap']<44:self.assertTrue(0<=r['next']<=1)
        with np.load('data/demo_weights.npz') as z:
            n=FieldGRU();n.w={k:z[k] for k in n.w};x=race(900)[0][0]
            p,q=n.predict(x,float(z['temperature']))
            np.testing.assert_allclose(p,[[r['win'] for r in f['rows']] for f in payload['frames'][:-1]],atol=1e-8)
    def test_no_future_and_permutation(self):
        net=FieldGRU();x=race(4)[0][0];p,q=net.predict(x)
        t=net.predict(x[:8,::-1])
        np.testing.assert_allclose(p[:8,::-1],t[0])
        np.testing.assert_allclose(q[:8,::-1],t[1])
    def test_archived_format(self):
        drivers=[str(i) for i in range(12)]
        fixture={'Results':[dict(Driver=dict(driverId=i),position=str(int(i)+1),grid=str(int(i)+1)) for i in drivers],
                 'PitStops':[dict(driverId='3',lap='3')],
                 'Laps':[dict(number=str(k),Timings=[dict(driverId=i,time='1:30.000') for i in drivers]) for k in range(1,11)]}
        with patch.object(historical,'rows',side_effect=lambda f,n,key:fixture[key]):
            x,w,y=historical.build(None,10)
            self.assertEqual((9,12,len(FEATURES)),x.shape)
            self.assertEqual(y[1,sorted(drivers).index('3')],1)
            self.assertEqual(w,0)
    def test_geometry(self):
        for angles in wings.MODES.values():
            for part,angle in zip(wings.PARTS,angles):
                v,f=wings.mesh(part,angle)
                edges=Counter((k,l) for a,b,c in f for k,l in [(a,b),(b,c),(c,a)])
                for a,b in edges:self.assertEqual((edges[a,b],edges[b,a]),(1,1))
                self.assertGreater(sum(np.dot(v[a],np.cross(v[b],v[c])) for a,b,c in f),0)
    def test_energy(self):
        for u in [0,.14,1]:
            r=energy.simulate(u)
            self.assertTrue(all(12-1e-7<=v['soc_pct']<=92+1e-7 for v in r))
            self.assertAlmostEqual(sum(v['charge_J']-v['draw_J'] for v in r),energy.CAP*r[-1]['soc_pct']/100-energy.START,places=5)
            for v in r:
                self.assertAlmostEqual(v['brake_J'],v['friction_J']+v['charge_J']/energy.ETA_C,places=6)
    def test_history(self):
        with open('data/grand_prix_winners.csv') as f:
            rows=list(csv.DictReader(f))
        self.assertEqual(len(set((r['year'],r['round']) for r in rows)),252)
        self.assertEqual(Counter(r['winner_code'] for r in rows if r['year']=='2025'),
                         {'VER':8,'NOR':7,'PIA':7,'RUS':2})
if __name__=='__main__':unittest.main()
