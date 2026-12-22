import json,unittest
from pathlib import Path
import numpy as np
from tempfile import TemporaryDirectory
from fingerprints import read_csv,synthetic
from v3_models import OUT,GROUPS,explain,fit_tracks
from simulate import race
from model import FieldGRU
from local_board import SCRIPTS

def payload(name):
    return json.loads((OUT/(name+'.js')).read_text().split('=',1)[1].strip().rstrip(';'))
class V3(unittest.TestCase):
    def test_position_bridge(self):
        from position_bridge import load_ledger,orders,publish
        rows=json.loads(Path('examples/position.json').read_text())
        ledger=load_ledger(Path('examples/ledger.csv'))
        snapshots=list(orders(rows,ledger))
        self.assertEqual(len(snapshots),3)
        self.assertEqual([r['rank'] for r in snapshots[-1]['entries']],[2,1,4,3])
        with TemporaryDirectory() as td:
            path=Path(td)/'standings.json'
            publish(snapshots[0],path)
            before=json.loads(path.read_text())
            publish(snapshots[0],path)
            self.assertEqual(json.loads(path.read_text()),before)
            publish(snapshots[-1],path)
            self.assertGreater(json.loads(path.read_text())['seq'],before['seq'])
    def test_shap_identity(self):
        p=payload('circuit_models')
        frames=json.loads(Path('data/replay.js').read_text().split('=',1)[1].strip().rstrip(';'))['frames']
        phi=np.array(p['shap'])
        self.assertEqual(phi.shape,(43,20,len(GROUPS)))
        np.testing.assert_allclose(.05+phi.sum(-1),[[r['win'] for r in f['rows']] for f in frames[:-1]],atol=4e-10)
        np.testing.assert_allclose(phi.sum(1),0,atol=2e-9)
    def test_shap_prefix(self):
        x=race(900)[0][0]
        with np.load(OUT.parent/'demo_weights.npz',allow_pickle=False) as z:
            net=FieldGRU();net.w={k:z[k] for k in net.w}
            actual=explain(net,float(z['temperature']),x[:8])
        np.testing.assert_allclose(actual,payload('circuit_models')['shap'][:8],atol=2e-10)
    def test_tracks(self):
        data=payload('circuit_models')
        self.assertEqual(len(data['tracks']),3)
        for track in data['tracks']:
            for k,m in track['models'].items():
                self.assertEqual(len(m['weights']),len(data['features'][k])+1)
                self.assertTrue(0<m['brier']<1)
                self.assertTrue(0<m['rate']<1)
    def test_encoder_replay(self):
        x,y=synthetic();d=payload('fingerprint_data')
        with np.load(OUT/'encoder.npz') as arr:
            a,b,c,o,mu,std=[arr['arr_'+str(j)] for j in range(6)]
            test=(x[-20:]-mu)/std
            inp=np.stack([np.roll(test,-k,axis=1) for k in range(-4,5)],axis=2).reshape(-1,36)
            inp[:,16:24]=0
            h=np.tanh(inp@a+b).reshape((20,128,12))
            emb=np.concatenate([h.mean(1),h.std(1)],axis=1)
        np.testing.assert_allclose(emb,d['embedding'],atol=1e-8)
        self.assertEqual(d['labels'],y[-20:])
    def test_lap_csv_contract(self):
        with TemporaryDirectory() as td:
            file=Path(td)/'VER.csv'
            file.write_text('distance_fraction,speed_kmh,throttle_pct,brake,gear\n'+''.join(f'{i/500},{220+i/10},70,0,5\n' for i in range(501)))
            self.assertEqual(read_csv(file).shape,(128,4))
            file.write_text('speed_kmh\n201')
            with self.assertRaises(ValueError):read_csv(file)
    def test_board_assets(self):
        self.assertIn('data/v3/circuit_models.js',SCRIPTS)
        self.assertNotIn('local/standings.json',SCRIPTS)
        self.assertTrue(all(Path(x).is_file() and x.endswith('.js') for x in SCRIPTS))
if __name__=='__main__':unittest.main()
