"""Local, offline signal and adapter checks. Only use the original test devices."""
import sys,unittest,tempfile,shutil
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio,engine,library,equipment as eq
from studio import *
class Native(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory(prefix='fvgfx-')
        self.addCleanup(tmp.cleanup)
        self.base=Path(tmp.name).resolve()
        for mod in (library,studio,engine):
            self.addCleanup(setattr,mod,'PROJECTS',mod.PROJECTS)
            mod.PROJECTS=self.base/'projects'
        self.addCleanup(setattr,eq,'ROOT',eq.ROOT)
        eq.ROOT=self.base/'devices'
        eq.ROOT.mkdir()
        self.p=routes('new',dict(title='native test'))
        self.t=track('Keys',0,'pad')
        self.t['notes']=[[0,1.8,60,105,0],[.12,1.5,64,87,0],[2,1,67,93,0]]
        self.p['tracks']=[self.t]
    def reg(self,p,role='sample'):
        d=routes('inspect',dict(path=str(p),role=role))
        return routes('register',dict(path=d['path'],sha=d['sha'],role=role,confirm=True))['key']
    def audio(self,n=F,split=False):
        with Mixer(validate(self.p)) as m:
            if not split:return m.render(0,n)[0]
            return np.concatenate([m.render(0,3523)[0],m.render(3523,7791)[0],m.render(11314,n-11314)[0]])
    def test_dsp(self):
        dry=self.audio()
        self.assertGreater(abs(dry).max(),.05)
        for k,d in eq.BUILTIN.items():
            self.t['fx']=[dict(device=k,params={'mid':7} if k=='eq' else {'band11':6} if k=='graphic' else {})]
            wet=self.audio()
            self.assertTrue(np.isfinite(wet).all())
            self.assertTrue(np.allclose(self.audio(split=True),wet,atol=.00001),k)
            if k!='width':self.assertFalse(np.allclose(dry,wet),k)
            self.t['fx'][0]['bypass']=True
            np.testing.assert_array_equal(dry,self.audio())
        self.t['fx']=[dict(device='drive',range=[.5,1.5])]
        wet=self.audio()
        np.testing.assert_array_equal(wet[:11025],dry[:11025])
        np.testing.assert_array_equal(wet[33075:],dry[33075:])
        self.assertGreater(np.max(abs(wet-dry)),.01)
        self.t['fx']=[dict(device='delay',params={'time':-4})]
        with self.assertRaises(ValueError):validate(self.p)
    def test_audition_registered_instrument(self):
        from desktop import arranger
        from arranger_test import example,args
        q=args(example('hardrock'))
        first=arranger.render(q)['doc']['tracks'][0]
        arc=self.reg(APP/'devices/CLAP/Arc.clap')
        q['sources']={'theme':arc}
        doc=arranger.render(q)['doc']
        self.assertEqual(doc['tracks'][0]['voice'],arc)
        self.assertEqual(first['notes'],doc['tracks'][0]['notes'])
        with Mixer(doc) as mix:self.assertGreater(abs(mix.render(0,12000)[0]).max(),.01)
        for bad in ({'theme':'drive'},{'theme':'dev_unknown'},{'theme':'clubkit'},{'undefined':'pno'}):
            with self.assertRaises(ValueError):arranger.render(dict(q,sources=bad))

    def test_host(self):
        arc=self.reg(APP/'devices/CLAP/Arc.clap')
        trim=self.reg(APP/'devices/CLAP/Trim.clap')
        half=self.reg(APP/'devices/VST3/Half.vst3')
        self.t.update(voice=arc,voiceParams={'7':.9})
        dry=self.audio();self.assertGreater(abs(dry).max(),.025)
        self.t['fx']=[dict(device=trim,params={'7':.8})]
        self.p['fx']=[dict(device=half)]
        wet=self.audio()
        np.testing.assert_allclose(wet,dry*.4,atol=1e-6)
        np.testing.assert_allclose(wet,self.audio(split=True),atol=1e-6)
        for kind in ('wav','flac'):
            data=routes('export',dict(doc=self.p,kind=kind,region=[0,2]))
            samples,sr=sf.read(data['path'])
            self.assertEqual(sr,F)
            np.testing.assert_allclose(samples,wet,atol=1e-6)
        self.assertFalse(any(w.proc for w in list(eq._active)))
        routes('unregister',dict(device=half,confirm=True))
        with self.assertRaises(ValueError):self.audio()
        self.p['fx'][0]['bypass']=True
        self.assertGreater(abs(self.audio()).max(),.01)
    def test_data(self):
        note=self.base/'鍵盤 1.wav'
        sf.write(note,.8*np.sin(np.arange(F)*2*np.pi*262/F),F)
        self.t['voice']=self.reg(note)
        a=self.audio()
        self.assertGreater(abs(a).max(),.03)
        sfz=self.base/'test.sfz'
        sfz.write_text('<group> lovel=12 hivel=127\n<region> sample=鍵盤 1.wav pitch_keycenter=C4 lokey=40 hikey=77','utf-8')
        self.t['voice']=self.reg(sfz)
        np.testing.assert_allclose(a,self.audio(),atol=1e-6)
        ir=self.base/'教会.flac'
        sf.write(ir,np.r_[1.,np.zeros(2534),.3,np.zeros(2351),.2],F)
        key=self.reg(ir,'ir')
        self.t['fx']=[dict(device=key,params={'mix':50})]
        self.assertFalse(np.allclose(a,self.audio()))
        np.testing.assert_allclose(self.audio(),self.audio(split=True),atol=1e-6)
        sfz.write_text('<region> sample=../file.wav','utf-8')
        with self.assertRaises(ValueError):self.reg(sfz)
        with self.assertRaises(ValueError):eq.info(r'\\remote\foo\abc.clap')
    def test_integrity(self):
        plugin=self.base/'my.clap'
        shutil.copyfile(APP/'devices/CLAP/Trim.clap',plugin)
        d=eq.info(plugin)
        with self.assertRaises(ValueError):routes('register',d)
        key=self.reg(plugin)
        with plugin.open('ab')as f:f.write(b'changed')
        self.t['fx']=[dict(device=key)]
        with self.assertRaises(ValueError):self.audio()
        with self.assertRaises(ValueError):routes('register',{**d,'confirm':True})
