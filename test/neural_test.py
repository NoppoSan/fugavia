"""Synthetic activations only. No downloads or trained model required."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))
import library as lib
import numpy as np
from desktop import neural
import rebuild_benchmark as bench


class DecodeTest(unittest.TestCase):
    def setUp(self):
        self.level = np.zeros((120, 88), 'f')
        self.attack = np.zeros_like(self.level)

    def note(self, key, a, b, strength, peak):
        self.level[a:b, key-21] = strength
        self.attack[a, key-21] = peak

    def result(self, seconds=1.39):
        return neural._decode(self.level, self.attack, seconds, neural.LABELS[2])

    def test_onset_replaces_weak_lead_in(self):
        self.note(62, 12, 52, .36, .42)
        self.note(62, 22, 52, .8, .91)
        self.attack[35, 62-21] = .46
        notes = self.result()
        self.assertEqual(len(notes), 1)
        self.assertAlmostEqual(notes[0][0], 22*neural._STEP)

    def test_repeated_attacks_and_no_overlap(self):
        self.note(67, 0, 75, .73, .85)
        self.attack[24, 67-21] = .78
        self.attack[51, 67-21] = .86
        self.note(67, 79, 119, .61, .72)
        notes = self.result(1.21)
        self.assertEqual([round(a/neural._STEP) for a, *_ in notes], [0, 24, 51, 79])
        self.assertTrue(all(a[1] <= b[0] for a, b in zip(notes, notes[1:])))
        self.assertLessEqual(notes[-1][1], 1.21)

    def test_weak_coincident_partial_and_real_octaves(self):
        self.note(48, 0, 32, .86, .9)
        self.note(60, 1, 30, .38, .4)
        self.note(67, 0, 32, .37, .55)
        self.note(52, 48, 79, .8, .8)
        self.note(64, 48, 79, .73, .8)
        self.note(76, 49, 98, .36, .5)
        self.note(71, 61, 76, .33, .64)
        self.assertEqual([n[2] for n in self.result()], [48, 52, 64, 76, 71])

    def test_legato_and_soft_note(self):
        self.level[8:55, 51] = np.linspace(.22, .84, 47)
        self.note(57, 26, 54, .31, .45)
        self.level[80:96, 50] = .2
        self.assertEqual([n[2] for n in self.result()], [72, 57])

    def test_octave_with_clear_attack_and_quiet_sustain(self):
        self.note(55, 5, 42, .83, .94)
        self.note(67, 5, 38, .31, .82)
        self.note(79, 5, 25, .3, .42)
        self.assertEqual(sorted(n[2] for n in self.result()), [55, 67])

    def test_gradual_reattack_keeps_separate_notes(self):
        self.note(60, 1, 70, .62, .76)
        self.attack[28:31, 60-21] = [.36, .47, .55]
        first, second = self.result()
        self.assertEqual(first[1], second[0])
        self.assertAlmostEqual(second[0], 28*neural._STEP)

    def test_slow_attack_uses_leading_shoulder_not_peak(self):
        self.level[15:46, 15] = np.minimum(.76, .21 + .06*np.arange(31))
        self.attack[15:22, 15] = [.35, .44, .50, .55, .61, .68, .77]
        note, = self.result()
        self.assertLess(abs(note[0]-15*neural._STEP), .050)
        self.assertEqual(note[2], 36)

    def test_independent_strikes_and_shared_drum_transients(self):
        matrix = np.zeros((3, 400))
        matrix[:, 40] = [1, .68, 0]
        matrix[:, 80] = [.55, 1, 0]
        matrix[:, 120] = [1, 1, .95]
        matrix[:, 160] = [0, 0, 1]
        hits = neural.drums(matrix, 2)
        strikes = {}
        for start, _, key, _ in hits:
            strikes.setdefault(start, []).append(key)
        self.assertEqual([sorted(keys) for keys in strikes.values()],
                         [[36], [38], [36, 38, 42], [42]])

    def test_unmatched_events_are_counted_once(self):
        p = lib.create('Test', 60)
        t = lib.track('Line')
        t['notes'] = [[0, .3, 48, 80, 0], [1, .5, 50, 80, 0]]
        events = [(0, 48), (0, 48), (.1, 60), (.2, 67), (.3, 65), (.9, 50), (1.05, 50)]
        self.assertEqual(bench.unmatched(p, {2: t}, 2, events),
                         dict(sameKey=1, nearStart=1, octave=1, partial=1, other=1))
        self.assertEqual(bench.unmatched(p, {}, 5, events)['other'], len(events))


if __name__ == '__main__':
    unittest.main()
