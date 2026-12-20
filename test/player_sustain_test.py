"""Use whichever profiles are present. The eight synthetic players always run."""
import sys
from pathlib import Path
from unittest import TestCase

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import equipment
import library as lib
from library import F, np
import rack
from desktop import live_voice as live


def single(key, seconds, pitch=60, velocity=96):
    t = lib.track('Test', voice='live_'+key)
    t['notes'] = [[0,seconds*2,pitch,velocity,0]]
    db = equipment.devices()
    return live.Voice(t, lib.Tempo(lib.create('Test',120)), db[t['voice']])


def seam_ratio(voice, seconds):
    """Compare all samples in and around each crossfade with the largest step elsewhere."""
    data = voice.render(0, (seconds+1)*F)
    wave, shift = voice.synth(voice.queue[0][2])
    if not isinstance(wave, live.SustainedNote):
        raise AssertionError('Sustain path was not reached')
    if not np.isfinite(data).all() or abs(data[(seconds-1)*F:(seconds*F)]).max()<1e-6:
        raise AssertionError('Silent tail or invalid sample')
    steps = np.abs(np.diff(data, axis=0))
    maximum = 0.
    for edge in wave.edges[1:-1]:
        at = shift+edge
        region = steps[at-wave.width-4:at+4]
        maximum = max(maximum, float(region.max()))
        region[:] = 0
        start = at-wave.width//2-29
        np.testing.assert_array_equal(voice.render(start, 2134), data[start:start+2134])
    return maximum/float(steps.max())


class PlayerTests(TestCase):
    def test_all_available_instruments_at_full_velocity(self):
        for key in sorted(set(live.NAMES) & live.profiles.available()):
            with self.subTest(key=key):
                voice = single(key, .55, velocity=127)
                audio = voice.render(0,F)
                peak = np.abs(audio).max()
                self.assertTrue(np.isfinite(audio).all())
                self.assertGreater(peak, .00001)
                self.assertLessEqual(peak, 1)
                split = np.vstack([voice.render(0,12003), voice.render(12003,F-12003)])
                np.testing.assert_array_equal(split,audio)
                np.testing.assert_array_equal(voice.render(4201,5200),audio[4201:9401])
        self.assertIn('アンプFXが必要',live.NAMES['gtr'])

    def test_held_notes(self):
        for key in sorted(set(live.NAMES) & live.profiles.available()):
            if not live.sustained(key,None):
                continue
            for seconds in (45,80):
                with self.subTest(key=key,seconds=seconds):
                    self.assertLessEqual(seam_ratio(single(key,seconds),seconds),1.5)

    def test_short_remainder_and_far_seek(self):
        # No last overlap may collide with its predecessor even one frame beyond the boundary.
        source = np.full((20*F,2), .2, dtype='f')
        for extra in (1, 10*F+1, live.SustainedNote.width, 163*F):
            note = live.SustainedNote(source, extra)
            self.assertEqual(len(note), len(source)+extra)
            for edge in note.edges[1:-1]:
                area = note[edge-note.width-8:edge+11]
                self.assertLess(np.abs(np.diff(area,axis=0)).max(),.0005)
            np.testing.assert_array_equal(note[-F:],source[-F:])

    def test_strike_before_first_hit_does_not_read_last(self):
        class Checked(np.ndarray):
            def __getitem__(self, indices):
                if isinstance(indices, np.ndarray) and (indices<0).any():
                    raise AssertionError('read before the first strike')
                return super().__getitem__(indices)
        hits = np.array([101, 1200]).view(Checked)
        audio = np.ones((2400,2),'f')
        rack.strike_curve(audio,0,hits,dict(strike=6,bloom=-3))
        np.testing.assert_array_equal(audio[:101],1.)
        self.assertGreater(audio[600,0],1.)
        after = np.ones((300,2),'f')
        rack.strike_curve(after,90,hits,dict(strike=6,bloom=-3))
        np.testing.assert_array_equal(after,audio[90:390])
