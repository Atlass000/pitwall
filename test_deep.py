import json,unittest
import numpy as np
from deep_models import TemporalNet, targets, stop_distribution, pack, batch, H
from train_deep import ROOT

class DeepLab(unittest.TestCase):
    def test_policy_reproduction(self):
        from policy_lab import Policy,evaluate,circuits
        net=Policy()
        with np.load(ROOT/'policy.npz',allow_pickle=False) as state:
            net.w=[state['arr_'+str(i)] for i in range(6)]
        rows=evaluate(circuits(np.random.default_rng(312),720),net)
        self.assertEqual(len(set(r['scenario'] for r in rows)),720)
        for r in rows:
            costs={key:r[key+'_s'] for key in ['wait','soft','hard']}
            self.assertEqual(r['teacher'],min(costs,key=costs.get))
            self.assertGreaterEqual(r['network_regret_s']+1e-8,costs[r['network']]-min(costs.values()))
        measured=np.mean([r['network_regret_s'] for r in rows])
        expected=json.loads((ROOT/'policy_summary.json').read_text())['results']['network']['mean_regret_s']
        self.assertAlmostEqual(measured,expected,places=6)

    def test_flag_costs(self):
        from policy_lab import tree
        q,stay,_=tree(np.array([[1.,22.,9.,.02,.6]]))
        self.assertAlmostEqual(q[0][0,0,18,0],stay[0,0,18])
        self.assertAlmostEqual(q[0][0,0,18,1],22-.58+.08)
        self.assertAlmostEqual(q[0][0,1,18,1],13+.22*(-.58+.08))
        self.assertAlmostEqual(q[1][0,0,18,0],stay[0,0,18]+.98*q[0][0,0,19].min()+.02*q[0][0,1,19].min())
    def test_censoring(self):
        stops=np.array([[0,1],[0,1],[1,np.nan],[0,1],[1,0]],float)
        c=np.arange(10).reshape((5,2))%4
        r,t=targets(stops,c)
        np.testing.assert_allclose(r[0,0],[0,0,1,np.nan,np.nan],equal_nan=True)
        self.assertEqual(t[0,0],c[2,0])
        self.assertTrue(np.isnan(r[2,1]).all())
        self.assertEqual(t[2,1],-1)
        self.assertEqual(r[4,0,0],1)
        self.assertEqual(t[4,1],-1)
    def test_horizon(self):
        q=np.array([.1,.2,.4,.5,.7])
        m,s=stop_distribution(q,3)
        np.testing.assert_allclose(m,[.1,.18,.288,0,0])
        self.assertAlmostEqual(s,.432)
        self.assertAlmostEqual(s+m.sum(),1.)
    def test_gradients(self):
        rng=np.random.default_rng(19)
        x=rng.normal(0,.25,(2,10,3,14))
        y=np.eye(3)[[0,2]]
        r=rng.integers(0,2,(2,10,3,H)).astype(float)
        r[:,7:,:,1:]=np.nan
        c=rng.integers(-1,4,(2,10,3))
        for flag in [False,True]:
            net=TemporalNet(flag,width=5)
            _,g=net.loss_grad(x,y,r,c)
            for name,a in net.w.items():
                ix=np.unravel_index(np.abs(g[name]).argmax(),a.shape)
                before=a[ix];eps=1e-5
                a[ix]=before+eps;hi=net.loss_grad(x,y,r,c)[0]
                a[ix]=before-eps;lo=net.loss_grad(x,y,r,c)[0]
                a[ix]=before
                self.assertAlmostEqual((hi-lo)/(2*eps),g[name][ix],places=6,msg=name)
    def test_causal_and_symmetric(self):
        a=batch([pack(109)])[0]
        for mode in ['attention','tcn']:
            net,temp=TemporalNet.load(ROOT/(mode+'.npz'))
            p,q,c=net.predict(a,temp)
            np.testing.assert_allclose(p.sum(-1),1.,atol=1e-10)
            np.testing.assert_allclose(c.sum(-1),1.,atol=1e-10)
            self.assertTrue(((q>=0)&(q<=1)).all())
            for full,prefix in zip((p,q,c),net.predict(a[:,:11,::-1],temp)):
                np.testing.assert_allclose(full[:,:11,::-1],prefix,atol=1e-10)
            short=net.predict(a[:,:1],temp)
            np.testing.assert_allclose(short[0],p[:,:1],atol=1e-10)
            altered=a.copy();altered[:,0]+=1
            np.testing.assert_allclose(net.predict(altered,temp)[0][:,16:],p[:,16:],atol=1e-10)
    def test_dashboard_parity(self):
        obj=json.loads((ROOT/'experiments.js').read_text().split('=',1)[1].strip().rstrip(';'))
        self.assertEqual(obj['report']['test_races'],60)
        x=pack(900)[0][None]
        for name,label in [('attention','Attention'),('tcn','TCN')]:
            net,t=TemporalNet.load(ROOT/(name+'.npz'))
            p,q,c=net.predict(x,t)
            d=obj['race'][label]
            np.testing.assert_allclose(p[0],d['win'],atol=1e-7)
            np.testing.assert_allclose(c[0],d['compound'],atol=1e-7)
            m,s=stop_distribution(q,np.arange(43,0,-1)[None,:,None])
            np.testing.assert_allclose(m[0],d['first'],atol=1e-7)
            self.assertTrue((m[0,-1,:,1:]==0).all())
if __name__=='__main__':unittest.main()
