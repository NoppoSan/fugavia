"""MIDI waveform tiles use actual dry audio. No recording or output device."""
import base64
import copy
import unittest
from unittest.mock import patch

import numpy as np

import engine
import library as lib
from desktop import lane_wave as lane


class WaveTiles(unittest.TestCase):
    def setUp(self):
        self.row = lib.track('Keys', voice='pno')
        self.row['notes'] = [[1, 1, 60, 80, 0], [8.75, 1.5, 64, 93, 0]]
        self.req = dict(id=lib.uid(), tempo=[[0, 120], [2, 60]], track=self.row, page=0)

    def render(self, page=0):
        out = lane.peaks(dict(self.req, page=page))
        return np.frombuffer(base64.b64decode(out['data']), dtype=np.uint8)

    def test_tempo_and_continuation_match_real_playback(self):
        tiles = np.concatenate([self.render(), self.render(1)])
        self.assertEqual(len(tiles), 2 * lane.RATE * lane.PAGE)
        self.assertFalse(tiles[:lane.RATE//2].any())
        self.assertTrue(tiles[lane.RATE//2:lane.RATE].any())
        self.assertTrue(tiles[lane.RATE*8:lane.RATE*9].any())
        strip = engine.Strip(self.req, self.row, lib.Tempo(self.req))
        try:
            signal = strip.raw(0, lib.F * 2 * lane.PAGE)
            peaks = np.abs(signal).reshape(-1, lane.BIN*2).max(axis=1)
            expected = np.rint(np.sqrt(np.clip(peaks, 0, 1))*255).astype('u1')
            np.testing.assert_array_equal(tiles, expected)
        finally:
            strip.close()

    def test_dry_ignores_inserts_clips_and_fader_without_mutation(self):
        expected = self.render()
        self.row.update(vol=-45, pan=1, mute=True, fx=[dict(device='nonexistent')],
                        clips=[dict(src='never.wav')], eq=[6, 6, 6])
        saved = copy.deepcopy(self.req)
        np.testing.assert_array_equal(expected, self.render())
        self.assertEqual(self.req, saved)
        self.row['notes'] = []
        self.assertFalse(self.render().any())

    def test_never_start_external_or_missing_instruments(self):
        self.row['voice'] = 'dev_external'
        with patch('engine.Strip') as make:
            with patch('equipment.devices', return_value={'dev_external':dict(format='vst3')}):
                self.assertEqual(lane.peaks(self.req), dict(unavailable='external'))
            with patch('equipment.devices', return_value={}):
                self.assertEqual(lane.peaks(self.req), dict(unavailable='missing'))
            make.assert_not_called()

    def test_cancel_invalid_range_and_audio(self):
        self.assertEqual(lane.peaks(self.req, lambda: True), dict(busy=True))
        with patch('engine.Strip') as make:
            interrupted = iter([False,True])
            self.assertEqual(lane.peaks(self.req, lambda: next(interrupted)), dict(busy=True))
            make.return_value.close.assert_called_once()
        for page in (-1, True, 0.5):
            with self.assertRaises(ValueError):
                self.render(page)
        self.row['mode']='audio'
        with self.assertRaises(ValueError):
            self.render()
