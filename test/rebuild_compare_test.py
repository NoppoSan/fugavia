import json
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np
import soundfile as sf

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equipment
import library as lib
from desktop import rebuild_compare as rc


class Comparison(unittest.TestCase):
    def setUp(self):
        t = np.arange(8401) / 8000
        y = np.sin(2*np.pi*t*440) * (((t > .1) & (t < .25)) + .5*((t > .54) & (t < .90)))
        self.x = np.column_stack((y, y*.5))
        self.keys = [(.1, 69), (.54, 69)]

    def check_delta(self, y, gain, pan):
        r = rc.compare(self.x, y, 8000, truth=self.keys, notes=self.keys)
        json.dumps(r, allow_nan=False)
        self.assertAlmostEqual(r['levelDb'], gain)
        self.assertAlmostEqual(r['timbreMeanDb'], 0)
        self.assertAlmostEqual(r['timbreMaxDb'], 0)
        self.assertAlmostEqual(r['panMeanDb'], abs(pan))
        self.assertTrue(r['bands'])
        for row in r['bands']:
            self.assertAlmostEqual(row['panDeltaDb'], pan)
        self.assertEqual(r['envelopeCorrelation'], 1)
        self.assertEqual(r['onset']['reference'], 2)
        self.assertEqual(r['onset']['f1'], 1)
        self.assertEqual(r['pitch']['f1'], 1)

    def test_identity(self):
        self.check_delta(self.x, 0, 0)

    def test_gain(self):
        self.check_delta(self.x * 10**(-6/20), -6, 0)

    def test_swap(self):
        self.check_delta(self.x[:, ::-1], 0, -40*np.log10(2))

    def test_note_matching_is_one_to_one_and_pitch_specific(self):
        r = rc.compare(self.x, self.x, 8000, truth=self.keys,
                       notes=[(.59, 69), (.15, 69), (.1, 69), (.54, 68)])
        self.assertEqual(r['pitch']['matched'], 2)
        self.assertAlmostEqual(r['pitch']['f1'], 2/3)
        r = rc.compare(self.x, self.x, 8000, truth=self.keys, notes=[(.151, 69), (.54, 70)])
        self.assertEqual(r['pitch']['f1'], 0)

    def test_shift_and_missing_tail(self):
        for delay, f1 in [(400, 1), (480, 0)]:
            r = rc.compare(self.x, np.pad(self.x, ((delay, 0), (0, 0))), 8000)
            self.assertEqual(r['onset']['f1'], f1)
            self.assertLess(r['envelopeCorrelation'], 1)
            self.assertIsNone(r['pitch'])
        short = rc.compare(self.x, self.x[:3000], 8000)
        self.assertAlmostEqual(short['onset']['f1'], 2/3)
        self.assertLess(short['levelDb'], 0)

    def test_missing_energy_and_undefined_scores(self):
        r = rc.compare(self.x, np.zeros(10), 8000)
        self.assertTrue(r['replaySilent'])
        self.assertIsNone(r['levelDb'])
        self.assertIsNone(r['panMeanDb'])
        self.assertEqual(r['onset']['f1'], 0)
        json.dumps(rc.compare([0], [0]), allow_nan=False)
        self.assertIsNone(rc.compare([0], [0])['onset']['f1'])
        r = rc.compare(self.x[:, 0], np.sin(2*np.pi*np.arange(len(self.x))/8), 8000)
        self.assertGreater(r['timbreMaxDb'], 10)

    def test_invalid(self):
        for value in ([], [np.nan], np.ones((4, 3))):
            with self.assertRaises(ValueError):
                rc.compare(value, self.x)
        with self.assertRaises(ValueError):
            rc.compare(self.x, self.x, truth=self.keys)


class Grouping(unittest.TestCase):
    def test_independent_take_round_trip(self):
        with tempfile.TemporaryDirectory() as temp:
            root = Path(temp).resolve()
            with patch.object(lib, 'PROJECTS', root), patch.object(equipment, 'ROOT', root/'devices'):
                self.round_trip()

    def round_trip(self):
        p = lib.create('groups')
        lib.init(p['id'])
        p['rebuild'] = dict(mix='instruments')
        rows = [lib.track('same', voice='ep') for _ in range(2)]
        for j, t in enumerate(rows):
            t.update(vol=-6, mute=True, sourceRole='notes', stemIndex=2,
                     notes=[[j, .4, 60+j, 90, 0]])
        other = lib.track('same', voice='ep')
        other.update(solo=True, notes=[[0, 1, 80, 115, 0]])
        p['tracks'] = [other] + rows
        truth = {2: [(0, 60), (.5, 61)]}
        dry = rc.instruments(p, 2)
        ref = rc.render(p, dry, 2*lib.F)
        self.assertGreater(abs(ref).max(), .001)
        for j in reversed(range(6)):
            src = 'audio/stem-' + str(j+1) + '.wav'
            sf.write(lib.media(p['id'], src), ref, lib.F, subtype='FLOAT')
            p.setdefault('references', []).append(dict(src=src, name='part', stemIndex=j, len=2))
        before = lib.dump(p['tracks'])
        p['rebuild']['reports']=[dict(stem=2,volume=-6,trials=2),dict(stem=4,fitted=True),
                                 dict(stem=1,fitted=False,trials=1,volume=0)]
        results = rc.compare_project(p, truth)
        self.assertEqual([r['stemIndex'] for r in results if r['fitted']], [2,4])
        self.assertEqual(before, lib.dump(p['tracks']))
        self.assertEqual([r['stemIndex'] for r in results], [0, 1, 2, 4, 5])
        self.assertEqual(results[2]['pitch']['f1'], 1)
        self.assertAlmostEqual(results[2]['levelDb'], 0)
        self.assertAlmostEqual(results[2]['timbreMaxDb'], 0)
        self.assertIsNone(results[3]['pitch'])
        self.assertTrue(results[3]['replaySilent'])
        from test import rebuild_benchmark
        originals = {t['id']:dict(t,vol=-18,voice='pno') for t in rows}
        snapshot = lib.dump(p)
        measured = rebuild_benchmark.fit_comparison(p,originals,truth,results)
        self.assertEqual(lib.dump(p),snapshot)
        self.assertEqual(measured[2]['beforeVoices'],['pno'])
        self.assertEqual(measured[2]['afterVoices'],['ep'])
        self.assertAlmostEqual(measured[2]['sameVoiceBefore']['levelDb'],-12,places=3)
        self.assertAlmostEqual(measured[2]['after']['levelDb'],0)
        self.assertIsNone(measured[3]['before']['levelDb'])
        lib.save(p, first=True)
        self.assertEqual(lib.read(p['id'])['rebuild']['comparison']['parts'], results)
        rows[0].update(vol=-4)
        self.assertEqual(rc.instruments(p, 2)[0]['vol'], -4)


if __name__ == '__main__':
    unittest.main()
