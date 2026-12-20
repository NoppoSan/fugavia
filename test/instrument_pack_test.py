"""Synthetic pack tests. They never require a network, existing song or sound library."""
from pathlib import Path
import hashlib
import json
import os
import sys
import subprocess
import tempfile
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equipment
import engine
import library
from library import np, F
import soundfile as sf
from desktop import instrument_packs as packs, live_voice as live
from desktop.orchestra import profiles


class Pack(unittest.TestCase):
    def setUp(self):
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        root = Path(temp.name).resolve()
        self.enterContext(patch.object(equipment, 'ROOT', root/'devices'))
        profiles.available.cache_clear()
        self.addCleanup(profiles.available.cache_clear)
        self.folder = root/'Pack'
        self.folder.mkdir()
        self.source = self.folder/'test.wav'
        t = np.arange(F) / F
        sf.write(self.source, .25 * np.sin(t*2*np.pi*261.63), F)
        self.row = dict(file='test.wav', pitch=60, root=60, velocity=96, articulation='base',
                        sha256=hashlib.sha256(self.source.read_bytes()).hexdigest())
        self.spec = dict(format=packs.FORMAT, id='example', name='Test', kind='sustain',
                         source='Generated sine', version='1', license='Synthetic', samples=[self.row])
        self.doc = library.create('QA')

    def install(self):
        (self.folder/'pack.json').write_text(json.dumps(self.spec), encoding='utf8')
        return packs.install(self.folder, self.spec['name'], self.doc)

    def voice(self, key, pitch=60, duration=1, velocity=96):
        track = library.track('Test', voice=key)
        track['notes'] = [[0, 2*duration, pitch, velocity, 0]]
        return live.Voice(track, library.Tempo(self.doc), equipment.devices()[key])

    def test_no_library(self):
        # The renderer keeps its instrument tables for the lifetime of the audio process.
        # Start an independent audio process without an installed profile.
        code = '''
import sys, json
sys.path[:0] = json.loads(sys.argv[1])
from instrument_pack_test import Pack, profiles
case = Pack('test_no_library')
case.setUp()
try:
    profiles.INDEX = case.folder.parent / 'missing.json'
    case.check_empty_profile()
finally:
    case.doCleanups()
'''
        subprocess.run([sys.executable, '-B', '-E', '-s', '-c', code,
                        json.dumps([str(Path(__file__).parent), *sys.path])], check=True)

    def check_empty_profile(self):
        keys = {k for k in equipment.devices() if k.startswith('live_')}
        self.assertEqual(keys, {'live_'+k for k in profiles.SYNTH})
        self.assertEqual(len(keys), 8)
        for key in sorted(keys):
            with self.subTest(key=key):
                x = self.voice(key).render(0, F)
                self.assertGreater(abs(x).max(), 0)
        track = library.track('Test', voice='live_halo')
        track.update(mode='midi', notes=[[0, 1, 60, 96, 0]])
        self.doc['tracks'] = [track]
        with engine.Mixer(self.doc, devices=equipment.devices()) as mixer:
            self.assertGreater(abs(mixer.render(0, F)[0]).max(), 0)

    def test_three_second_key_preview(self):
        from desktop import mcp_studio
        import output_win
        key = self.install()
        with patch.object(output_win, 'Output') as sink:
            sink.return_value.write.return_value = 0
            reply = mcp_studio.preview(dict(doc=self.doc, arguments=dict(
                kind='key', instrument=key, pitch=64, velocity=99, duration=3)))
            self.assertEqual(reply['pitch'], 64)
            blocks = [c.args[0] for c in sink.return_value.write.call_args_list]
            self.assertTrue(all(0 < len(b) <= F for b in blocks))
            self.assertEqual(sum(map(len, blocks)), round(3.15*F))
            self.assertGreater(abs(blocks[-2]).max(), .01)

    def test_all_kinds(self):
        for kind in packs.KINDS:
            with self.subTest(kind=kind):
                self.spec.update(id='qa_'+kind, kind=kind)
                key = self.install()
                self.assertEqual(key, 'live_pack_qa_'+kind)
                self.assertIn(key, equipment.public())
                v = self.voice(key)
                x = v.render(0, F)
                self.assertTrue(np.isfinite(x).all())
                self.assertGreater(abs(x).max(), .01)
                np.testing.assert_array_equal(x[2267:25161], self.voice(key).render(2267, 22894))
                np.testing.assert_array_equal(x, np.vstack([v.render(0, 8123), v.render(8123, F-8123)]))
                for n in (0, 127):
                    y = self.voice(key, n).render(0, F)
                    self.assertGreater(abs(y).max(), 0)
                self.assertLess(abs(self.voice(key, velocity=30).render(0, F)).max(), abs(x).max())
                long = self.voice(key, duration=45)
                y = long.render(40*F, F)
                self.assertEqual(bool(np.any(y)), kind in ('sustain', 'choir'))

    def test_pack_sustains_offline_with_seamless_seek(self):
        with patch('socket.socket', side_effect=AssertionError('network in pack import')):
            for kind in ('sustain', 'choir'):
                self.spec.update(id='long_'+kind,kind=kind)
                key = self.install()
                for duration in (45, 80):
                    voice = self.voice(key, duration=duration)
                    rendered = voice.render(0, duration*F)
                    note, shift = voice.synth(voice.queue[0][2])
                    steps = abs(np.diff(rendered,axis=0))
                    maximum = 0.
                    for edge in note.edges[1:-1]:
                        left = edge + shift - note.width - 4
                        right = edge + shift + 4
                        maximum = max(maximum, steps[left:right].max())
                        steps[left:right] = 0
                        np.testing.assert_array_equal(voice.render(left,right-left), rendered[left:right])
                    self.assertLessEqual(maximum,1.5*steps.max())

    def test_gain_is_shared_between_samples_and_outside_the_index(self):
        quiet = self.folder/'quiet.wav'
        sf.write(quiet, sf.read(self.source)[0] * .25, F)
        self.spec['samples'].append(dict(self.row, file=quiet.name, pitch=61, root=61,
                                         sha256=hashlib.sha256(quiet.read_bytes()).hexdigest()))
        key = self.install()
        directory = packs.storage()/'example'
        self.assertEqual((directory/'pack.json').read_bytes(), (self.folder/'pack.json').read_bytes())
        self.assertEqual((directory/quiet.name).read_bytes(), quiet.read_bytes())
        level = directory/'level.json'
        gain = json.loads(level.read_text())['gain']
        self.assertAlmostEqual(gain, .88/.25)
        def peak(pitch):
            return abs(self.voice(key,pitch=pitch,velocity=90).render(0, F//2)).max()
        loud = peak(60)
        self.assertTrue(.2 < loud < .7)
        self.assertAlmostEqual(peak(61)/loud,.25,places=3)
        level.write_text('{"gain":999}')
        self.assertEqual(packs.scan(),{})
        level.unlink()
        self.assertEqual(packs.scan()['pack_example']['gain'],gain)
        self.assertFalse(level.exists())
        self.assertEqual(packs._gain(1e-5),64)

    def test_limit_errors_include_actual_and_limit(self):
        with patch.dict(self.spec,samples=[self.row]*513), self.assertRaisesRegex(ValueError,'513.*512'):
            self.install()
        for limit, mb in [('MEDIA_LIMIT',32),('TOTAL_LIMIT',512)]:
            maximum = getattr(packs,limit)
            with self.assertRaisesRegex(packs.PackError,f'{maximum+1:,}.*{mb} MiB.*{maximum:,}'):
                packs._limit(maximum+1,maximum,'単音')
            with patch.object(packs,limit,15), self.assertRaisesRegex(ValueError,f'{self.source.stat().st_size:,}.*15 バイト'):
                self.install()
        self.assertFalse((packs.storage()/'example').exists())

    def test_reject_and_no_partial_registration(self):
        for changes in (dict(id='..'), dict(name=' '), dict(source=''), dict(license=''), dict(kind='model')):
            with patch.dict(self.spec, changes), self.assertRaises(ValueError):
                self.install()
        for changes in (dict(sha256='0'*64), dict(file='../test.wav'), dict(file='test.exe'),
                        dict(file='con.wav'), dict(root=True), dict(velocity=0), dict(pitch=128)):
            with patch.dict(self.row, changes), self.assertRaises(ValueError):
                self.install()
        for limit in ('MEDIA_LIMIT','TOTAL_LIMIT','INDEX_LIMIT'):
            with patch.object(packs, limit, 15), self.assertRaises(ValueError):
                self.install()
        extra = self.folder/'extra.txt'
        extra.touch()
        with self.assertRaises(ValueError):
            self.install()
        extra.unlink()
        self.doc['references'] = [dict(src='audio/ref.wav', sourceHash=self.row['sha256'])]
        with self.assertRaisesRegex(ValueError, '原曲'):
            self.install()
        self.doc.pop('references')
        self.assertEqual({}, packs.scan())
        self.install()
        with self.assertRaises(ValueError):
            self.install()
        (packs.storage()/'example'/'test.wav').write_bytes(b'invalid')
        self.assertNotIn('live_pack_example', equipment.devices())

    def test_reject_hard_link_and_fake_audio(self):
        link = self.folder.parent/'linked.wav'
        os.link(self.source, link)
        with self.assertRaises(ValueError):
            self.install()
        link.unlink()
        self.source.write_bytes(b'invalid')
        self.row['sha256'] = hashlib.sha256(self.source.read_bytes()).hexdigest()
        with self.assertRaisesRegex(ValueError, '^対応する WAV または FLAC の単音を指定してください$'):
            self.install()
        self.assertFalse((packs.storage()/'example').exists())

    def test_missing_one_profile_preserves_others(self):
        data = dict(instruments={'bass':dict(samples=[dict(file='absent.wav', bytes=42)]),
                                 'vc':dict(samples=[dict(file='test.wav', bytes=self.source.stat().st_size)])},
                    base=self.folder)
        with patch.object(profiles, 'local', return_value=data):
            self.assertEqual(profiles.available(), profiles.SYNTH | {'vc'})
