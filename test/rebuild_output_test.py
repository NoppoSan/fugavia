"""Regression tests for a score-only instrumental mix and the voice exception."""
import copy
from pathlib import Path
import sys
import tempfile
import unittest
from unittest.mock import patch
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import library as lib
import numpy as np
import soundfile as sf
import engine
import equipment
import studio
from desktop import rebuild, rebuild_legacy, rebuild_compare


class RebuildOutput(unittest.TestCase):
    def setUp(self):
        root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(lib, 'PROJECTS', root/'projects'))
        self.enterContext(patch.object(equipment, 'ROOT', root/'devices'))
        self.wave = np.tile(np.sin(np.arange(lib.F)*.031)[:, None], (1, 2)).astype('f')
        self.path = root/'original.wav'
        sf.write(self.path, .1*self.wave, lib.F)

    def build(self, level, instrumental=True):
        stems = np.zeros((6, lib.F, 2), 'f')
        if instrumental:
            stems[1] = .08 * self.wave
        stems[3] = level * self.wave
        with (patch.object(rebuild.neural, 'split', return_value=stems),
              patch.object(rebuild.neural, 'session', return_value=None),
              patch.object(rebuild.neural, 'tempo', return_value=120),
              patch.object(rebuild.neural, 'detect', return_value=[[0., 1., 45, 90]]) as detect):
            p = rebuild.build(dict(title='Test', path=str(self.path)))
        self.assertEqual(detect.call_count, int(instrumental))
        if instrumental:
            self.assertEqual(detect.call_args.args[-1], rebuild.neural.LABELS[1])
        return p

    def export(self, p):
        return Path(studio.export(dict(doc=p))['path']).read_bytes()

    def test_graphic_blocks_and_faint_scale(self):
        import rack
        tone=np.column_stack([np.sin(2*np.pi*1000*np.arange(lib.F)/lib.F)]*2).astype('f')
        def drive(chunk):
            y=tone.copy()
            with __import__('contextlib').closing(rack.Stage(equipment.BUILTIN['graphic'],{'band17':-9})) as stage:
                for i in range(0,len(y),chunk):
                    stage.run(y[i:i+chunk],i,None)
            return y
        one=drive(lib.F)
        self.assertTrue(np.allclose(one,drive(1024)))
        self.assertAlmostEqual(20*np.log10(np.std(one[3000:])/np.std(tone[3000:])),-9,places=2)
        p=lib.create('hot')
        lib.init(p['id'])
        src,scale=rebuild.save_audio(p,'hot',tone*1.32)
        decoded,sr=sf.read(lib.media(p['id'],src))
        self.assertLess(abs(decoded*scale-tone*1.32).max(),.000001)

    def test_without_any_reference_files(self):
        for level in (0., .0009, .04):
            p = self.build(level)
            self.assertTrue(all(r['src'].endswith('.flac') for r in p['references']))
            self.assertEqual(sf.info(lib.media(p['id'],p['references'][0]['src'])).subtype,'PCM_24')
            self.assertFalse(list(lib.folder(p['id']).rglob('notes-*.wav')))
            self.assertNotIn(b'sampleMap', lib.dump(p))
            self.assertNotIn(b'samplePlay', lib.dump(p))
            self.assertEqual([t['mode'] for t in p['tracks']], ['midi'] + ['audio']*int(level > .01))
            before = self.export(p)
            self.assertTrue(any(before[100:]))
            with engine.Mixer(p, ref=0) as ref:
                self.assertGreater(abs(ref.render(0, 512)[0]).max(), .05)
            for r in p['references']:
                lib.media(p['id'], r['src']).unlink()
            self.assertTrue(all(r['missing'] for r in rebuild_compare.compare_project(p)))
            p.pop('references')
            self.assertEqual(self.export(p), before)
            p['tracks'][0]['notes'].clear()
            if level > .01:
                self.assertNotEqual(self.export(p), before)
            else:
                self.assertEqual(lib.duration(p), 0)

    def test_voice_is_an_editable_clip_only(self):
        p = self.build(.12, False)
        t, = p['tracks']
        self.assertEqual((t['voice'], t['mode'], t['notes']), ('', 'audio', []))
        self.assertEqual(len(t['clips']), 1)
        before = self.export(p)
        t['eq'] = [12, -5, 4]
        self.assertNotEqual(self.export(p), before)

    def legacy(self, mix):
        p = lib.create('Old')
        i = p['id']
        lib.init(i)
        p['rebuild'] = dict(mix=mix)
        part = lib.track('Note', voice='ep')
        part.update(sourceRole='notes', stemIndex=2, mute=mix == 'stems', notes=[[0, 1, 60, 90, 0]],
                    vol=-3, altGain=-9, samplePlay=mix == 'samples',
                    sampleMap=dict(src='audio/notes-3.wav', keys=[]))
        p['tracks'].append(part)
        for j in (2, 3):
            src = 'audio/stem-' + str(j+1) + '.wav'
            sf.write(lib.media(i, src), self.wave*.05, lib.F)
            t = lib.track('Stem', src=src, dur=1)
            t.update(sourceRole='stem', stemIndex=j, mute=True)
            p['tracks'].append(t)
        p['tracks'].append(dict(part, id=lib.uid(), stemIndex=3, voice='choir'))
        lib.media(i, 'audio/notes-3.wav').write_bytes(b'obsolete')
        lib.current(i).write_bytes(lib.dump(p))
        return p

    def test_legacy_read_and_save_are_separate(self):
        for mode in ('samples', 'stems', 'instruments'):
            raw = self.legacy(mode)
            i = raw['id']
            before = lib.current(i).read_bytes()
            doc = studio.routes('load', dict(id=i))
            self.assertEqual(lib.current(i).read_bytes(), before)
            t, vocal = doc['tracks']
            self.assertEqual(t['vol'], -3 if mode == 'instruments' else -9)
            self.assertFalse(t['mute'] or vocal['mute'])
            self.assertEqual(vocal['mode'], 'audio')
            self.assertEqual(len(doc['references']), 1)
            self.assertEqual(rebuild_legacy.unused_bytes(doc), 8)
            self.assertEqual(lib.validate(copy.deepcopy(raw)), doc)
            self.assertEqual(lib.validate(copy.deepcopy(doc)), doc)
            lib.save(doc)
            for key in (b'samplePlay', b'sampleMap', b'altGain'):
                self.assertNotIn(key, lib.current(i).read_bytes())
            self.assertEqual(lib.media(i, 'audio/notes-3.wav').read_bytes(), b'obsolete')
            fork = studio.fork_doc(doc, 'Copy')
            self.assertFalse(lib.media(fork['id'], 'audio/notes-3.wav').exists())
            self.assertEqual(self.export(fork), self.export(doc))


if __name__ == '__main__':
    unittest.main()
