"""An uninstalled player leaves the rest of the arrangement audible."""
import tempfile
import unittest
from pathlib import Path
import numpy as np
import engine
import library as lib
from desktop import songfile, mcp_edit


class MissingPlayer(unittest.TestCase):
    def test_retired_player_preserves_notes_and_other_parts(self):
        with tempfile.TemporaryDirectory() as folder:
            target = Path(folder)/'old.fuga'
            with songfile.Song(Path(folder)) as song:
                song.doc = lib.create('Study')
                line = lib.track('A', voice='take_retired_00')
                line['notes'] = [[0, .75, 64, 80, 0]]
                other = lib.track('B', voice='pno')
                other['notes'] = [[0, .75, 60, 85, 0]]
                song.doc['tracks'] = [line, other]
                song.save(target)
            with songfile.open_song(target, work=Path(folder)) as song:
                self.assertEqual(song.missing_devices, [line['voice']])
                self.assertEqual(song.doc['tracks'][0]['notes'], line['notes'])
                db = mcp_edit.playback_devices(song.doc)
                with engine.Mixer(song.doc, devices=db) as mix:
                    self.assertFalse(np.any(mix.strips[0].raw(0, 8192)))
                    self.assertGreater(np.max(np.abs(mix.render(0, 8192)[0])), .0001)
