import unittest, json, csv, tempfile
from pathlib import Path
import numpy as np
from v4_networks import WinnerNet,adjacency
from train_v4 import OUT
from model import softmax
from simulate import race
from double_dqn import world,evaluate
from real_weekends import build,anchors,plan,SCHEMA
from backtest_v4 import backtest

def artificial(year,n=6):
    # Deliberately tiny fixture to exercise every split. Never produce provider labels.
    codes=['AAA','BBB','CCC','DDD','EEE','FFF','GGG'][:n]
    roster=[dict(code=c,grid=j+1,team=str(j//2)) for j,c in enumerate(codes)]
    laps=[]
    for k in range(1,13):
        for j,c in enumerate(codes):
            if j==n-1 and k>8:continue
            laps.append(dict(code=c,lap=k,end=90*k+j*(1.1+.09*k),lap_time=90+.09*j,
                pit=k==5 and j==3,compound='SOFT' if k<6 else 'MEDIUM',age=k if k<6 else k-5,
                flag='1',signals=[.65,.92,.60,.2,.67]))
    return dict(origin='fixture',version='unit-test',title='Artificial',roster=roster,year=year,
                round=1,scheduled=12,laps=laps,weather=[dict(t=85,rain=False)],winner='AAA')

class V4(unittest.TestCase):
    def test_parameters(self):
        x=np.stack([race(i)[0][0][:5,:] for i in (5,6)])
        for name in ('graph','transformer'):
            net=WinnerNet(name,width=6)
            y=np.array([4,7])
            _,grad=net.loss_grad(x,y)
            for key,v in net.w.items():
                idx=np.unravel_index(abs(grad[key]).argmax(),v.shape)
                old=v[idx];eps=1e-5
                v[idx]=old+eps;hi=net.loss_grad(x,y)[0]
                v[idx]=old-eps;lo=net.loss_grad(x,y)[0];v[idx]=old
                self.assertAlmostEqual(grad[key][idx],(hi-lo)/(2*eps),places=6,msg=key)
    def test_network_cut(self):
        data=json.loads((OUT/'models.js').read_text().split('=',1)[1].strip().rstrip(';'))
        x=race(900)[0][0][None]
        for name in ['Graph','Transformer']:
            model,t=WinnerNet.load(OUT/(name.lower()+'.npz'))
            scores=softmax(model.forward(x)[0]/t)
            np.testing.assert_allclose(scores[0],data['forecasts'][name],atol=1e-7)
            other=softmax(model.forward(x[:,:8,::-1])[0]/t)
            np.testing.assert_allclose(scores[:,:8,::-1],other,atol=1e-10)
        for g in adjacency(x):
            self.assertTrue((np.count_nonzero(g,axis=-1)<=1).all())
            self.assertTrue((np.count_nonzero(g,axis=(-2,-1))==19).all())
    def test_policy_run(self):
        with np.load(OUT/'double_dqn.npz') as z:w=[z[k] for k in z.files]
        env=world(9083,512)
        p,_=evaluate(w,env);r,_=evaluate(w,env,True)
        report=json.loads((OUT/'ddqn.js').read_text().split('=',1)[1].strip().rstrip(';'))
        self.assertAlmostEqual((p-r).mean(),report['stats']['all']['delta'])
    def test_timestamp_isolation(self):
        event=artificial(2023)
        d=build(event)
        self.assertEqual(d['x'].shape,(11,6,len(SCHEMA)))
        event['winner']='BBB'
        for r in event['laps']:
            if r['lap']>6:r.update(signals=[.1]*5,pit=True)
        event['weather'].append(dict(t=600,rain=True))
        np.testing.assert_array_equal(build(event)['x'][:6],d['x'][:6])
        self.assertTrue(np.isnan(d['haz'][-1,-1]).all())
        self.assertIn('FFF',anchors(event)['frames'][-1]['omitted'])
    def test_chronology(self):
        self.assertEqual(len(plan('examples/chronological.csv')),38)
        with tempfile.TemporaryDirectory() as td:
            path=Path(td)/'bad.csv'
            path.write_text('year,round,laps,split\n2023,1,12,test\n2024,1,12,train\n')
            with self.assertRaises(ValueError):plan(path)
    def test_offline_end_to_end(self):
        with tempfile.TemporaryDirectory() as td:
            root=Path(td)
            p=root/'plan.csv'
            p.write_text('year,round,laps,split\n2022,1,12,train\n2023,1,12,validation\n2024,1,12,test\n')
            for y in range(2022,2025):
                (root/f'{y}_01.json').write_text(json.dumps(artificial(y,5+y-2022)))
            with self.assertRaises(ValueError):backtest(p,1,root)
            res=backtest(p,1,root,True)
            self.assertEqual(len(res['metrics']),8)
            self.assertEqual(res['source'],'fixture')
            self.assertTrue(all(np.isfinite(r['nll']) for r in res['metrics'].values()))

if __name__=='__main__':unittest.main()
