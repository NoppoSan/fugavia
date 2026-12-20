"""Offline synthetic material, no music files and no plug-in host."""
import sys, unittest, tempfile, time
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import library as lib
import numpy as np
import soundfile as sf
import engine, equipment
from desktop import songfile, song_session, review, part_work, mcp_edit, mcp_history
F=lib.F

class ResonanceTests(unittest.TestCase):
    def setUp(self):
        home=tempfile.TemporaryDirectory()
        self.addCleanup(home.cleanup)
        self.root=Path(home.name).resolve()
        patched=patch.object(lib,'PROJECTS',self.root/'projects')
        patched.start()
        self.addCleanup(patched.stop)
        self.files=song_session.WindowsFiles(self.root/'workspace')
        self.addCleanup(self.files.release)
        d=self.files.apply('file-new',{})['doc']
        self.doc=d
        self.file=self.root/'source.fuga'
        t=np.arange(F*2)[:,None]/F
        self.bed=(.042*np.sin(251*t))*np.ones((1,2))
        self.stem=.118*np.sin(812*t)*np.exp(-t)*np.array([1,.94])
        self.wav=self.root/'single.wav'
        self.mix=lib.media(d['id'],'audio/mix.wav')
        sf.write(self.wav,self.stem,F,subtype='FLOAT')
        sf.write(self.mix,self.stem+self.bed,F,subtype='FLOAT')
        self.a=lib.track('Ensemble',src='audio/mix.wav',dur=2)
        self.m=lib.track('Part',voice='bronze')
        self.m.update(notes=[[.4,.68,54,84,0],[2.,1.25,50,97,0]],vol=-5)
        d['tracks']=[self.a,self.m]
        d['references']=[dict(src='audio/mix.wav',name='Mix',len=2)]
        self.files.apply('file-save',dict(path=str(self.file),doc=deepcopy(d)))
        self.slots=dict(strike=str(self.wav),stem=str(self.wav))
        self.before=self.file.read_bytes()

    def edit(self,tool='shape_resonance',groups=None,**a):
        args=dict(track=self.m['id'],seconds=0,hz=129) if tool=='shape_resonance' else dict(track=self.a['id'],beat=0)
        args.update(version=4)
        args.update(a)
        return mcp_edit.prepare(dict(doc=self.doc,slots=self.slots,tool=tool,version=4,
                                     arguments=args,groups=groups or []))

    def test_reference_and_path_are_rejected(self):
        self.slots['strike']=str(self.mix)
        self.assertIn('refused',self.edit())
        self.assertIn('refused',self.edit(path='x'))
        self.assertIn('refused',self.edit('subtract_stem',version=3))
        self.assertIn('refused',self.edit('subtract_stem',groups=[dict(kind='range',tracks=[self.a['id']],locked=True)]))
        self.assertIn('refused',self.edit('subtract_stem',beat=1))
        self.assertEqual(self.file.read_bytes(),self.before)

    def test_subtract_undo(self):
        result=self.edit('subtract_stem',reference=0)
        d=result['doc']
        p=d['tracks'][0]['clips'][0]['src']
        v=sf.read(lib.media(d['id'],p))[0]
        np.testing.assert_allclose(v,self.bed,atol=.000001)
        self.assertEqual(mcp_history.reverse(d,result['inverse']),self.doc)
        self.assertEqual(self.before,self.file.read_bytes())

    def test_midi_seek_and_measure(self):
        d=self.edit()['doc']
        with engine.Mixer(d) as mx:
            full=mx.render(0,2*F)[0]
            part=mx.render(11911,21213)[0]
            np.testing.assert_allclose(full[11911:33124],part,atol=1.e-6)
        result=part_work.attacks(d,dict(track=self.m['id'],start=0,end=3),time.monotonic()+8)
        self.assertEqual(len(result['events']),2)
        self.assertTrue(all(abs(r['edgeDb'])<160 for r in result['events']))
        d['tracks'][1]['notes'][1][2]+=4
        with engine.Mixer(d) as m:changed=m.render(0,2*F)[0]
        np.testing.assert_array_equal(full[:F],changed[:F])
        self.assertGreater(abs(full[F:]-changed[F:]).max(),.01)

    def test_instrument_and_limits(self):
        self.assertIn('bronze',equipment.public())
        with self.assertRaises(ValueError):
            self.m['voiceParams']=dict(edge=100)
            lib.validate(self.doc)
        self.m['voiceParams']={}
        self.m.update(mallet='../x',strikeHz=66)
        with self.assertRaises(ValueError):lib.validate(self.doc)

    def test_review_copy_portable(self):
        d=self.edit()['doc']
        target=self.root/'print.fuga'
        request=dict(doc=d,destination=str(target),sections=[dict(start=.1,end=2.5)])
        r=review.prepare(self.files,request)
        self.assertTrue(r['reopened'])
        self.assertTrue((self.root/'print（聴き比べ）.wav').is_file())
        self.assertEqual(r['comparison'][0]['after'],1.95)
        self.wav.unlink()
        with songfile.open_song(target,work=self.root) as copy,copy.workspace():
            self.assertFalse(copy.missing)
            with engine.Mixer(copy.doc) as m:
                rendered=m.render(0,F)[0]
            np.testing.assert_allclose(rendered,sf.read(target.with_suffix('.wav'),frames=F)[0],atol=1.e-6)
        with self.assertRaises(ValueError):review.prepare(self.files,request)
        self.assertEqual(self.before,self.file.read_bytes())
        self.assertEqual(self.files.original,self.doc)

    def test_low_note_decays_gradually_before_end(self):
        from desktop import bronze
        settings=equipment.values(equipment.INSTRUMENTS['bronze'],dict(tail=10,decay=1.8))
        x=bronze.section(41,0,11.,0,10*F,settings)
        # The late hum must not end at the buffer edge while still audible.
        reference=bronze.rms(x[:F])
        self.assertGreater(bronze.rms(x[2*F:3*F]),reference*.09)
        self.assertLess(bronze.rms(x[8*F:9*F]),reference*.012)
        self.assertLess(bronze.rms(x[-F//2:]),reference*.0004)
        self.assertLess(abs(x[-1]).max(),1.e-6)

    def test_bad_sections(self):
        for rows in [[],[dict(start=1,end=0)],[dict(start=0,end=1000)],[dict(start=0,end=3,path='x')]]:
            with self.assertRaises(ValueError):review.segments(self.doc,rows)
