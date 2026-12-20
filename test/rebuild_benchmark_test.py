import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
import rebuild_benchmark as bench
from rebuild_benchmark import lib, equipment, rc, F


class Benchmark(unittest.TestCase):
    def setUp(self):
        tmp = tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        root = Path(tmp.name).resolve()
        self.enterContext(patch.object(lib, 'PROJECTS', root/'projects'))
        self.enterContext(patch.object(equipment, 'ROOT', root/'devices'))

    def test_fixture_upper_bound(self):
        p, parts = bench.fixture()
        self.assertEqual(set(parts), {0, 1, 2, 4})
        self.assertEqual({int(n[0]//4) for t in p['tracks'] for n in t['notes']}, set(range(16)))
        self.assertEqual([len(t['notes']) for t in parts.values()], [208, 64, 48, 112])
        frames = round((lib.Tempo(p).sec(64) + 1.2)*F)
        clean = bench.reference(p, parts, frames)
        self.assertLess(abs(sum(clean.values())).max(), 1)
        for key, t in parts.items():
            np.testing.assert_allclose(rc.render(p, [t], frames), clean[key], atol=1e-6)

    def test_change_one_factor_and_preserve_seconds(self):
        p = lib.create('Control', 120)
        t = lib.track('Line', voice='finger')
        t.update(notes=[[.5, .5, 36, 96, 1], [1, .5, 43, 80, 1]], vol=-5, pan=.3)
        p['tracks'] = [t]
        ref = bench.reference(p, {1: t}, 2*F)
        result = lib.create('Replay', 60)
        result['rebuild'] = dict(mix='instruments')
        for beat, key, vel in [(.5, 43, 80), (.25, 36, 96)]:
            row = lib.track('Split', voice='pickbass')
            row.update(sourceRole='notes', stemIndex=1, vol=-23,
                       notes=[[beat, .25, key, vel, 1]], pan=-.8)
            result['tracks'].append(row)
        before = lib.dump([p, result])
        rows = bench.evaluate(p, {1: t}, ref, result)[1]
        self.assertEqual(lib.dump([p, result]), before)
        self.assertEqual(rows['A'], rows['C'])
        self.assertEqual(rows['B'], rows['D'])
        self.assertEqual(rows['C']['pitch']['f1'], 1)
        self.assertAlmostEqual(rows['A']['levelDb'], 0)
        self.assertGreater(rows['B']['timbreMeanDb'], 0)
        result['tracks'][0]['notes'][0][2] += 1
        changed = bench.evaluate(p, {1: t}, ref, result)[1]
        self.assertEqual(changed['B'], rows['B'])
        self.assertEqual(changed['C']['pitch']['f1'], .5)
        self.assertEqual(changed['C']['pitch'], changed['D']['pitch'])

    def test_missing_part_is_not_given_the_correct_instrument(self):
        p = lib.create('Control')
        t = lib.track('Line', voice='ep')
        t['notes'] = [[0, 1, 60, 90, 0]]
        p['tracks'] = [t]
        rows = bench.evaluate(p, {5: t}, bench.reference(p, {5: t}, 2*F), lib.create('Empty'))[5]
        self.assertIsNone(rows['selected'])
        self.assertIsNone(rows['B'])
        self.assertIsNone(rows['D'])
        self.assertTrue(rows['C']['replaySilent'])
        self.assertEqual(rows['C']['pitch']['f1'], 0)


if __name__ == '__main__':
    unittest.main()
