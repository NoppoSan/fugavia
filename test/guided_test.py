"""Offline checks. No user projects, API calls or external agent processes."""
import copy
import json
import os
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import library as lib
import engine
from desktop import guided as g, palette

MUSIC = dict(title='試作', story='呼びかけに笛が答えます。', bpm=152, meter='4/4', tonic='D',
             mode='minor', lead='vln', reply='flute', ensemble='orchestra', motion='driving', ending='quiet',
             A=dict(line='1-53|5-32|1664|5-00', roots='1545', energy='4'),
             B=dict(line='8-67|5-32|2-43|1---', roots='4651', energy='3'),
             C=dict(line='8-65|3-54|6-42|7---', roots='6345', energy='2'))

def material(seconds, **changes):
    p = dict(copy.deepcopy(MUSIC), **changes)
    if seconds >= 150:
        for key, source in zip('DEF','BAC'):
            p[key] = dict(p[source], line='3-5-' + p[source]['line'][4:])
    return p

def inputs(seconds=0, **changes):
    p=material(seconds, **changes)
    meter=list(map(int,p['meter'].split('/')))
    return dict(doc=lib.create('Private',p['bpm'],meter),plan=p,approved=True,seconds=seconds)

class Guided(unittest.TestCase):
    def test_four_durations_different_meters_and_roles(self):
        for seconds, meter, key, ensemble in [(0,'6/8','D','orchestra'),(60,'3/4','F#','chamber'),
                  (150,'4/4','C','electronic'),(240,'12/8','Ab','acoustic'),(60,'4/4','Bb','solo')]:
            args=inputs(seconds,meter=meter,tonic=key,ensemble=ensemble)
            original=copy.deepcopy(args)
            r=g.generate(args)
            score=r['doc']
            self.assertEqual(args,original)
            self.assertEqual(len(score['tracks']),len(g.roles(args['plan'])))
            self.assertEqual(score['fx'][0]['device'],'hall')
            self.assertGreaterEqual(len(score['markers']),2)
            self.assertAlmostEqual(r['length']*60/152,seconds,delta=6) if seconds else self.assertEqual(r['length'],24)
            for t in score['tracks']:
                self.assertTrue(t['expressive'])
                self.assertTrue(t['notes'])
                self.assertEqual(t['notes'],sorted(t['notes']))
                self.assertGreater(len(set(n[3] for n in t['notes'])),1)
                if t['voice'] in ('vln','flute','vc','horn'):
                    self.assertGreater(len(t['cc']['11']),20)
                if t['voice']=='pno':
                    self.assertEqual(t['cc']['64'][-1][1],0)
                ends={}
                for b,d,n,v,c in t['notes']:
                    self.assertLessEqual(b+d,r['length']+1e-6)
                    self.assertLessEqual(ends.get(n,0),b+1e-6)
                    ends[n]=b+d
            exported=lib.decode_midi(lib.export_midi(score))
            self.assertEqual(len(exported.tracks),len(score['tracks'])+1)

    def test_rearrangement_preserves_melody(self):
        soft,heavy=[g.generate(dict(inputs(150),density=v)) for v in (-1,1)]
        def melody(r):return [n[:3] for n in r['doc']['tracks'][0]['notes']]
        self.assertEqual(melody(soft),melody(heavy))
        self.assertGreater(heavy['notes'],soft['notes'])
        self.assertNotEqual(melody(soft),melody(g.generate(inputs(150,tonic='F'))))

    def test_unverified_invalid_and_cancelled(self):
        for edits in [dict(bpm=True),dict(ensemble='unknown'),dict(A=dict(MUSIC['A'],line='1-2|3')),
                      dict(A=MUSIC['B']),dict(C=dict(MUSIC['C'],roots='0000'))]:
            with self.assertRaises(ValueError):g.generate(inputs(**edits))
        with self.assertRaises(ValueError):g.generate(dict(inputs(),approved=False))
        with self.assertRaises(ValueError):g.generate(dict(inputs(),density=5))
        class Job:
            stage=[]
            def check(self):
                if len(self.stage)==2:raise InterruptedError()
            def phase(self,txt):self.stage.append(txt)
        task=inputs(150)
        with self.assertRaises(InterruptedError):g.generate(dict(task,_job=Job()))
        self.assertIn('5〜8小節',Job.stage[1])
        self.assertFalse(task['doc']['tracks'])

    def test_timpani_roundtrip_not_piano_or_drum(self):
        doc=lib.create('T')
        doc['tracks']=[lib.track('piano'),lib.track('percussion',1,'timp')]
        for t in doc['tracks']:t['notes']=[[0,1,48,90,0]]
        midi=lib.decode_midi(lib.export_midi(doc))
        part=lib.midi_score(midi,'fixture.mid')['tracks'][1]
        self.assertEqual((part['voice'],part['program'],part['channel']),('timp',47,1))
        self.assertEqual(part['notes'][0][4],1)
        self.assertEqual(lib.guess('ティンパニ',0,4),'timp')
        self.assertEqual(lib.guess('Drums',47,9),'kit')

    def test_palette_and_rejected_integrity(self):
        rows=palette.manifest(palette.ROOT)
        self.assertEqual(len(rows),236)
        self.assertEqual(sum(row[2]!='base' for row in rows),62)
        with self.assertRaises(ValueError):palette.verify(b'invalid','0'*64,7)

    def test_pack_skill_references_match_all_recordings(self):
        from desktop import banks
        root=palette.ROOT
        skill=root/'spec/skills/fugavia-instruments'
        refs=skill/'references'
        self.assertEqual((refs/'pack.md').read_text('utf8'),(root/'docs/instrument-packs.md').read_text('utf8'))
        guide=(skill/'SKILL.md').read_text('utf8')
        expected={}
        for group,rows in [('palette',palette.manifest(root)),('studio',banks.rows(root))]:
            plan=palette.plan(rows)
            self.assertEqual(plan['bytes'],sum(r[-1] for r in rows))
            self.assertEqual(plan['license'],'CC0 1.0')
            for commit in plan['versions'].values():
                self.assertIn(commit,guide)
            for key,pitch,style,*rest in rows:
                name=f'{group}-{key}.md'
                if group=='studio':
                    style='layer'+str(style)
                expected.setdefault(name,[]).append([key,pitch,style,*rest])
        self.assertEqual({f.name for f in refs.iterdir()},set(expected)|{'pack.md'})
        for name,rows in expected.items():
            self.assertIn(name,guide)
            lines=(refs/name).read_text('utf8').splitlines()
            self.assertCountEqual([json.loads(s) for s in lines if s.startswith('[')],rows)

    def test_offline_download_resume_and_checksum(self):
        import hashlib, io, wave
        from types import SimpleNamespace
        buf=io.BytesIO()
        with wave.open(buf,'wb') as sound:
            sound.setparams((2,2,44100,100,'NONE',''))
            sound.writeframes(bytes(400))
        data=buf.getvalue()
        sha=hashlib.sha256(data).hexdigest()
        table=[['pno',60,k,'VCSL','example.wav',sha,len(data)] for k in ('base','ff')]
        with tempfile.TemporaryDirectory() as tmp, patch.object(palette,'manifest',return_value=table), \
                patch('urllib.request.build_opener') as client:
            folder=Path(tmp).resolve()
            phases=[]
            job=SimpleNamespace(phase=phases.append,check=lambda:None)
            client.return_value.open.return_value=io.BytesIO(b'bad')
            with self.assertRaises(ValueError):palette.install(job,folder)
            self.assertFalse(list((folder/'instruments/palette').glob('*.wav')))
            client.return_value.open.return_value=io.BytesIO(data)
            self.assertEqual(palette.install(job,folder),2)
            palette.install(job,folder)
            self.assertEqual(client.return_value.open.call_count,2)
            bank={}
            extra=palette.available(bank,folder)
            self.assertTrue(palette.ready(bank,extra,folder))
            self.assertIn('2/2',phases[-1])
            from desktop import banks
            with patch.object(banks,'manifest',return_value=[['sax',60,1,'test sound.wav',sha,len(data)]]):
                plan=palette.plan(banks.rows(folder))
                client.reset_mock()
                for installer in (palette,banks):
                    with self.assertRaisesRegex(ValueError,'再確認'):
                        installer.install(job,folder,'stale')
                client.assert_not_called()
                client.return_value.open.return_value=io.BytesIO(data[:-1]+b'x')
                with self.assertRaises(ValueError):
                    banks.install(job,folder,plan['digest'])
                self.assertFalse(list((folder/'instruments/studio').glob('*.wav')))
                client.return_value.open.return_value=io.BytesIO(data)
                self.assertEqual(banks.install(job,folder,plan['digest']),1)
                self.assertEqual(banks.install(job,folder,plan['digest']),1)
                self.assertEqual(client.return_value.open.call_count,2)
                self.assertEqual(client.return_value.open.call_args.args[0],
                    'https://raw.githubusercontent.com/sgossner/VCSL/'+banks.REV+'/test%20sound.wav')

    def test_stereo_opt_in_layer_and_seeking(self):
        import numpy as np
        with tempfile.TemporaryDirectory() as tmp, patch.object(engine,'APP',Path(tmp)):
            d=Path(tmp)/'instruments';d.mkdir()
            x=np.arange(lib.F//2)/lib.F
            sides=np.column_stack((np.sin(440*x*6.28),.6*np.sin(650*x*6.28)))
            for name, y in [('a.wav',sides),('b.wav',sides[:,::-1])]:lib.sf.write(str(d/name),y,lib.F)
            with patch.dict(engine.BANK,{'vshort':[[60,'a.wav']]}), \
                    patch.dict(engine.LAYERS,{('vshort',60,'rr'):'b.wav'}):
                p=lib.create('Stereo')
                t=lib.track('A',0,'vshort')
                t['notes']=[[0,.6,60,92,0],[2,.6,60,92,0]]
                p['tracks']=[t]
                engine.sample.cache_clear()
                with engine.Mixer(p) as mix:
                    data=mix.strips[0].raw(0,3500)
                    np.testing.assert_array_equal(data[:,0],data[:,1])
                t['expressive']=True
                with engine.Mixer(p) as mix:
                    strip=mix.strips[0]
                    full=strip.raw(0,lib.F+3500)
                    self.assertGreater(np.max(abs(full[:,0]-full[:,1])),.01)
                    np.testing.assert_allclose(full[-3000:],strip.raw(lib.F+500,3000),atol=1e-6)
                    np.testing.assert_allclose(full[:3500],full[-3500:,::-1],atol=1e-5)
                engine.sample.cache_clear()

if __name__=='__main__':
    unittest.main()
