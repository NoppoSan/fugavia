import unittest, tempfile, sys
from pathlib import Path
import numpy as np
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import library as lib
import studio,engine,equipment
import soundfile as sf
from library import F
from desktop import neural,soundlab,live
from desktop.requests_win import Request

def make_bank(name, groups, license, labels=None):
    """Synthetic, registered SFZ fixture. A root key with two layers and two takes."""
    folder=equipment.ROOT/'Instruments'
    folder.mkdir()
    rows=[]
    for key, layers in groups.items():
        prefix=f'sw_last={key[0]} sw_label={labels[key[0]]} ' if labels else ''
        for j,takes in enumerate(layers):
            for num,wave in enumerate(takes,1):
                file=folder/f'take-{len(rows)}.wav'
                sf.write(file,wave,F,subtype='PCM_24')
                rows.append(f'<region> {prefix}key=60 lovel={j*63+1} hivel={63 if not j else 127} '
                            f'seq_length=2 seq_position={num} sample={file.name}')
    path=folder/(name+'.sfz')
    path.write_text('\n'.join(rows),encoding='utf8')
    return equipment.register(dict(path=str(path),sha=equipment.digest(path),confirm=True,license=license))


class StudioSounds(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        d=Path(tmp.name).resolve()
        for mod,key,value in [(equipment,'ROOT',d/'devices'),(lib,'PROJECTS',d/'projects')]:
            self.addCleanup(setattr,mod,key,getattr(mod,key))
            setattr(mod,key,value)
            value.mkdir()
        self.p=lib.create('Test')
        lib.init(self.p['id'])

    def test_models_require_verified_local_inputs(self):
        with tempfile.TemporaryDirectory() as tmp:
            folder=Path(tmp).resolve()
            fake=folder/'basic_pitch-0.4.0-py2.py3-none-any.whl'
            with patch.object(neural,'MODELS',folder/'local'), patch('urllib.request.urlopen',side_effect=AssertionError):
                with self.assertRaises(ValueError):neural.install(folder)
                fake.write_bytes(b'untrusted')
                with self.assertRaises(ValueError):neural.install(folder)
                self.assertFalse(neural.MODELS.exists())

    def test_inventory_and_stereo(self):
        t=np.arange(6000)/lib.F
        frames=lambda n:np.column_stack([.45*np.sin(n*t),.3*np.cos(2*n*t)])
        before=studio.inventory()
        key=make_bank('take',{60:[[frames(200),frames(300)],[frames(500),frames(700)]]},'test')
        after=studio.inventory()
        self.assertNotIn(key,before['voices'])
        self.assertIn(key,after['monitorVoices'])
        self.assertEqual(after['devices'][key]['rounds'],2)
        for vel in [42,112]:
            d=equipment.devices()[key]
            y=engine.pitched(key,60,1,0,800,d,{},vel,True,0)
            z=engine.pitched(key,60,1,0,800,d,{},vel,True,1)
            self.assertGreater(abs(y-z).max(),.1)
            self.assertGreater(abs(y[:,0]-y[:,1]).max(),.1)
            self.assertAlmostEqual(y[220,0],frames(200 if vel==42 else 500)[220,0],places=5)
        monitor=live.Voices()
        monitor.feed(key,144,60,100)
        self.assertGreater(abs(monitor.render(1000)).max(),.001)
        equipment.update(key,None)
        self.assertNotIn(key,studio.inventory()['monitorVoices'])
        with self.assertRaises(ValueError):engine.piano_note(key,60)

    def test_articulation_roundtrip(self):
        groups={}
        for switch,f in [(12,230),(14,480)]:
            takes=[.44*np.sin(np.arange(8600)*2*np.pi*(f+j*20)/lib.F) for j in range(4)]
            groups[switch,60]=[takes[:2],takes[2:]]
        key=make_bank('two',groups,'test',labels={12:'short',14:'long'})
        meta=studio.inventory()['devices'][key]
        self.assertEqual(meta['switches'],{'12':'short','14':'long'})
        self.assertEqual((meta['layers'],meta['rounds']),(2,2))
        t=lib.track('test',0,key)
        t['notes']=[[0,.2,60,96,0],[1,.2,60,96,0],[1,.1,14,90,0]]
        self.p['tracks']=[t]
        with engine.Mixer(lib.validate(self.p)) as m:
            def hz(start):
                y=m.render(start,4410)[0][:,0]
                return np.argmax(abs(np.fft.rfft(y)))*10
            self.assertEqual(hz(0),270)
            self.assertEqual(hz(lib.F//2),520)
        v=live.Voices()
        v.feed(key,144,14,96)
        self.assertEqual(len(v.keys),0)
        v.feed(key,144,60,96)
        self.assertEqual(v.keys[0]['sw'],14)

    def test_match_is_analysis_only(self):
        t=lib.track('synth',0,'wire_clean')
        t['notes']=[[0,1.,60,110,0]]
        self.p['tracks']=[t]
        args=dict(doc=self.p,track=t['id'],at=0,end=1,name='tone',confirm=True)
        out=soundlab.process('timbre',args)
        self.assertGreater(len(out['candidates']),1)
        self.assertEqual(len(out['profile']['harmonics']),16)
        import soundfile as sf
        src=lib.media(self.p['id'],'audio/lead.wav')
        src.parent.mkdir(parents=True,exist_ok=True)
        sf.write(src,.1*np.sin(np.arange(lib.F)*.04),lib.F)
        self.p['references']=[dict(name='ref',src='audio/lead.wav',len=1)]
        packet=dict(args,root=60,layers=1,paths=[str(src)])
        with self.assertRaises(ValueError):soundlab.process('sampler',packet)
        t['sourceRole']='vocal'
        with self.assertRaises(ValueError):soundlab.process('make-tone',args)
        self.assertFalse((equipment.ROOT/'Instruments').exists())
        del t['sourceRole']
        self.p['references']=[]
        for op in ['make-tone','sampler']:
            result=soundlab.process(op,packet)
            self.assertIn(result['key'],result['voices'])

    def test_separation_overlap_and_cancel(self):
        class Stub:
            def run(self,outputs,d):
                return [np.repeat(d['mix'][:,None]/6,6,axis=1)]
        for n in [20000,345000]:
            y=np.ones((n,2),'f')*.35
            np.testing.assert_allclose(neural.split(y,Request(),Stub()).sum(0),y,atol=1.e-6)
        job=Request();job.cancel()
        with self.assertRaises(ValueError):neural.split(y,job,Stub())
        with self.assertRaises(ValueError):neural.verify(neural.PITCH,b'bad')

    def test_cancel_print(self):
        part=lib.track('note',0,'pno')
        part['notes']=[[0,1,60,98,0]]
        self.p['tracks']=[part]
        job=Request();job.cancel()
        from desktop.requests_win import Cancelled
        with patch.object(studio,'PROJECTS',lib.PROJECTS),self.assertRaises(Cancelled):
            studio.export(dict(doc=self.p,kind='wav',_job=job))
        self.assertEqual(list(lib.inside(self.p['id'],'exports').iterdir()),[])

    def test_each_strike_counted_once(self):
        matrix=np.zeros((3,600))
        matrix[:,100]=[.4,.1,.005]
        matrix[:,200]=[.02,.2,.007]
        hits=neural.drums(matrix,3)
        self.assertEqual([n[2] for n in hits],[36,38])
