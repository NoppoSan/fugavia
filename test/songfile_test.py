"""Portable document tests use temporary media and local synthetic scores exclusively."""
import copy
import json
from pathlib import Path
import random
import stat
import struct
import sys
import tempfile
import unittest
from unittest.mock import patch
import warnings
import zipfile

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import library as lib
import numpy as np
import soundfile as sf
import equipment
import studio
from desktop import songfile as songs, song_archive as arc


def score(rng):
    doc = lib.create('合成 ' + str(rng.randrange(10**6)), rng.randrange(65, 180))
    doc['tempo'].append([8, rng.randrange(65, 180)])
    doc.update(markers=[[0, 'Start'], [8, '終止']], future={'ext': [True, None, '試験']},
               master=rng.randrange(-9, 4), meter=[rng.randint(2, 7), rng.choice([4, 8])])
    for j in range(rng.randrange(1, 5)):
        t = lib.track('Track '+str(j), j, rng.choice(['ep', 'pno', 'viola', 'finger']))
        t.update(notes=[[k/4, rng.uniform(.1, .9), rng.randint(38, 82), rng.randint(1, 120), j]
                        for k in range(rng.randint(2, 24))], cc={'11':[[0, 75],[4, 120]]},
                 eq=[0, rng.uniform(-5, 5), 1], pan=rng.uniform(-1, 1), vol=rng.uniform(-24, 3),
                 fx=[dict(device='comp', params=dict(ratio=2, threshold=-19))], channel=j)
        doc['tracks'].append(t)
    return doc


class SongTests(unittest.TestCase):
    def setUp(self):
        self.root = Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(lib, 'PROJECTS', self.root/'legacy'))
        self.enterContext(patch.object(equipment, 'ROOT', self.root/'devices'))
        self.path = self.root/('test'+songs.EXTENSION)
        self.s = self.enterContext(songs.Song(self.root))
        self.s.doc = score(random.Random(123))
        self.src = 'recordings/lead.wav'

    def add_audio(self):
        source = self.s.root/self.src
        sf.write(source, .15*np.sin(.04*np.arange(lib.F)), lib.F)
        self.s.doc['tracks'].append(lib.track('Voice', 1, '', self.src, 1))
        return source

    def test_random_round_trip_500(self):
        rng = random.Random(112307)
        for _ in range(500):
            original = score(rng)
            self.s.doc = copy.deepcopy(original)
            self.s.save(self.path, backups=0)
            with songs.open_song(self.path, work=self.root) as opened:
                self.assertEqual(opened.doc, original)
                self.assertEqual(opened.missing, set())
        self.assertFalse(Path(str(self.path)+'1').exists())

    def test_packed_and_derived_references_and_future_fields(self):
        source = self.add_audio()
        self.s.doc['references'] = []
        for name, extra in [('original', {}), ('split', dict(stemIndex=1))]:
            src = 'audio/'+name+'.wav'
            (self.s.root/src).write_bytes(source.read_bytes())
            self.s.doc['references'].append(dict(kind='reference', name=name, src=src, len=1, **extra))
        self.s.meta['futureField'] = [7]
        (self.s.root/'audio'/'notes-1.wav').write_bytes(b'old')
        self.s.save(self.path)
        with zipfile.ZipFile(self.path) as z:
            self.assertEqual(set(z.namelist()), {'song.json','meta.json','audio/original.wav',self.src})
            self.assertEqual(z.getinfo('song.json').compress_type, zipfile.ZIP_DEFLATED)
            self.assertEqual(z.getinfo(self.src).compress_type, zipfile.ZIP_STORED)
        with songs.open_song(self.path) as opened:
            self.assertEqual(opened.derived, {'audio/split.wav'})
            self.assertFalse(opened.missing)
            self.assertEqual(opened.warnings, [])
            self.assertEqual(opened.meta['assets']['audio/original.wav']['kind'], 'reference')
            self.assertEqual(opened.meta['assets'][self.src]['kind'], 'audio')
            self.assertEqual(opened.doc, self.s.doc)
            opened.relink('audio/split.wav', source)
            opened.meta['assets'][self.src]['future'] = 'ok'
            opened.pack_all()
        with songs.open_song(self.path) as opened:
            self.assertEqual(opened.meta['futureField'], [7])
            self.assertEqual(opened.meta['assets'][self.src]['future'], 'ok')
            self.assertFalse(opened.derived)
            self.assertEqual((opened.root/'audio/split.wav').read_bytes(), source.read_bytes())

    def test_isolated_same_id_and_repeated_data(self):
        self.add_audio()
        self.s.doc['future']['pattern'] = 'abcd'*80000
        self.s.save(self.path)
        with songs.open_song(self.path) as first, songs.open_song(self.path) as second:
            i = first.doc['id']
            with first.workspace():
                self.assertEqual(lib.folder(i), first.root)
                with second.workspace():
                    self.assertEqual(lib.folder(i), second.root)
                    with self.assertRaises(ValueError):
                        lib.folder('another')
                    lib.media(i, self.src).write_bytes(b'changed')
                self.assertEqual(lib.folder(i), first.root)
                self.assertEqual(lib.media(i, self.src).read_bytes(), (self.s.root/self.src).read_bytes())
            self.assertEqual(lib.folder(i), lib.PROJECTS/i)
            self.assertEqual(first.doc, self.s.doc)

    def test_legacy_rebuilt_project_strips_old_takes(self):
        i = self.s.doc['id']
        root = lib.init(i)
        self.s.doc['rebuild'] = dict(mix='samples')
        self.s.doc['tracks'][0].update(sampleMap=dict(src='audio/notes-1.wav'),
                                       samplePlay=True, altGain=-8, sourceRole='notes', stemIndex=0)
        old = root/'audio/notes-1.wav'
        old.write_bytes(b'old')
        for j in (0, 3):
            src = 'audio/stem-'+str(j+1)+'.wav'
            sf.write(root/src, np.full(lib.F, .03, 'f'), lib.F)
            t = lib.track('old stem', src=src, dur=1)
            t.update(sourceRole='stem', stemIndex=j, mute=True)
            self.s.doc['tracks'].append(t)
        original = lib.dump(self.s.doc)
        lib.current(i).write_bytes(original)
        songs.convert_project(i, self.path)
        with songs.open_song(self.path) as s:
            self.assertEqual(s.doc['tracks'][0]['vol'], -8)
            self.assertEqual(s.doc['tracks'][-1]['mode'], 'audio')
            self.assertEqual(s.derived, {'audio/stem-1.wav'})
            self.assertTrue((s.root/'audio/stem-4.wav').is_file())
            self.assertNotIn(b'sampleMap', lib.dump(s.doc))
            self.assertFalse((s.root/'audio/notes-1.wav').exists())
        self.assertEqual(lib.current(i).read_bytes(), original)
        self.assertEqual(old.read_bytes(), b'old')

    def test_external_missing_relink_pack_and_move(self):
        source = self.add_audio()
        folder = self.s.unpack_all(self.path)
        with zipfile.ZipFile(self.path) as z:
            self.assertNotIn(self.src, z.namelist())
            data = json.loads(z.read('meta.json'))
            self.assertEqual(data['assets'][self.src]['path'], folder.name+'/'+self.src)
        with songs.open_song(self.path) as opened:
            self.assertFalse(opened.missing)
            self.assertEqual((opened.root/self.src).read_bytes(), source.read_bytes())
        (folder/self.src).unlink()
        with songs.open_song(self.path) as opened:
            self.assertEqual(opened.missing, {self.src})
            self.assertEqual(opened.doc, self.s.doc)
            with self.assertRaises(ValueError):
                opened.pack_all()
            opened.relink(self.src, source)
            opened.pack_all()
        with songs.open_song(self.path) as packed:
            self.assertFalse(packed.missing)
            self.assertEqual(packed.meta['assets'][self.src]['storage'], 'packed')

    def test_previous_format_audio_equivalence_and_untouched_original(self):
        p = self.s.doc
        i = p['id']
        root = lib.init(i)
        midi = lib.export_midi(p)
        (root/'midi/part.mid').write_bytes(midi)
        p['conductor'] = 'midi/part.mid'
        clip = self.add_audio()
        (root/self.src).write_bytes(clip.read_bytes())
        (root/'notes/mix.md').write_text('Test', encoding='utf8')
        for sub in ('cache','versions','exports'):
            (root/sub/'excluded.bin').write_bytes(b'old')
        (root/'audio/notes-3.wav').write_bytes(b'old')
        lib.save(p, first=True, checkpoint=True)
        baseline = Path(studio.export(dict(doc=p))['path']).read_bytes()
        def snapshot():
            return {f.relative_to(root):(f.stat().st_mtime_ns,f.read_bytes())
                    for f in root.rglob('*') if f.is_file()}
        before = snapshot()
        songs.convert_project(i, self.path)
        with songs.open_song(self.path) as opened:
            self.assertEqual(opened.doc, p)
            self.assertEqual((opened.root/'notes/mix.md').read_text('utf8'), 'Test')
            self.assertEqual((opened.root/p['conductor']).read_bytes(), midi)
            self.assertFalse((opened.root/'audio/notes-3.wav').exists())
            for sub in ('cache','versions','exports'):
                self.assertFalse(list((opened.root/sub).iterdir()))
            with opened.workspace():
                self.assertNotEqual(lib.folder(i), root)
                self.assertEqual(Path(studio.export(dict(doc=opened.doc))['path']).read_bytes(), baseline)
            self.assertEqual(lib.folder(i), root)
        self.assertEqual(snapshot(), before)

    def test_backup_order_and_failed_verification(self):
        for n in range(4):
            self.s.doc['title'] = 'v'+str(n)
            self.s.save(self.path, backups=2)
        for suffix, version in [('', 'v3'), ('1', 'v2'), ('2', 'v1')]:
            with songs.open_song(str(self.path)+suffix) as opened:
                self.assertEqual(opened.doc['title'], version)
        before = self.path.read_bytes()
        with patch.object(songs, 'read_archive', side_effect=OSError):
            with self.assertRaises(ValueError):
                self.s.save()
        self.assertFalse(list(self.root.glob('*.partial')))
        original_replace = songs.os.replace
        def fail_commit(src, dst):
            if dst == self.path:
                raise PermissionError
            return original_replace(src, dst)
        with patch.object(songs.os, 'replace', side_effect=fail_commit):
            with self.assertRaises(ValueError):
                self.s.save()
        self.assertEqual(self.path.read_bytes(), before)
        self.assertEqual(Path(str(self.path)+'1').read_bytes(), before)
        for bad in (-1, True, 33):
            with self.assertRaises(ValueError):
                self.s.save(backups=bad)
        self.assertEqual(self.path.read_bytes(), before)
        self.s.save(self.root/('copy'+songs.EXTENSION), copy=True)
        self.assertEqual(self.s.path, self.path)

    def test_user_text_and_json_notes(self):
        text = 'A'+chr(58)+'/B https'+chr(58)+'//example.invalid'
        self.s.doc.update(title=text, markers=[[0, text]], log=[{'text':text}])
        self.s.doc['tracks'][0]['name'] = text
        for name, data in [('memo.json', lib.dump({'line':text}).decode()), ('memo.txt', text)]:
            (self.s.root/'notes'/name).write_text(data, encoding='utf-8')
        self.s.save(self.path)
        with songs.open_song(self.path, work=self.root) as other:
            self.assertEqual(other.doc['title'], text)
            self.assertEqual((other.root/'notes/memo.txt').read_text(), text)
            self.assertTrue((other.root/'notes/memo.json').is_file())

    def test_private_data_and_legacy_material_are_rejected(self):
        for item in [{'devicePath':'X'+chr(58)+'/personal/tool.dll'}, {'deep':[{'connectionToken':'test'}]},
                     {'canary':'test'}, {'nested': float('inf')}]:
            self.s.doc['unknown'] = item
            with self.assertRaises(ValueError):
                self.s.save(self.path)
        del self.s.doc['unknown']
        self.s.doc['tracks'][0]['samplePlay'] = True
        with self.assertRaises(ValueError):
            self.s.save(self.path)
        self.assertFalse(self.path.exists())

    def archive(self, items=(), **changes):
        with warnings.catch_warnings(), zipfile.ZipFile(self.path, 'w') as z:
            warnings.simplefilter('ignore', UserWarning)
            z.writestr('meta.json', lib.dump(dict(self.s.meta, **changes)))
            z.writestr('song.json', lib.dump(self.s.doc))
            for name, data in items:
                z.writestr(name, data)

    def refused(self):
        before = self.path.read_bytes()
        with self.assertRaises(ValueError):
            with songs.open_song(self.path, work=self.root):
                self.fail('unsafe file opened')
        self.assertEqual(self.path.read_bytes(), before)

    def test_bad_item_names_duplicates_and_links(self):
        for name in ['../outside.wav', 'audio/../x.wav', 'audio/sub/a.wav', '/audio/a.wav',
                     'audio/'+chr(67)+chr(58)+'/a.wav', 'audio/CON.wav', 'notes/lpt1.md',
                     'notes/com¹.md', 'notes/AUX .txt', 'audio/..\\file.wav', 'audio/run.dll',
                     'notes/a.js', 'cache/a.wav', 'audio/notes-4.wav', 'notes/s.txt:ads',
                     'notes/q.txt ', 'notes/a?.md', 'midi/x.wav', 'song.json']:
            with self.subTest(name=name):
                self.archive([(name, b'data')])
                self.refused()
        self.archive([('notes/A.txt', b'a'), ('notes/a.txt', b'b')])
        self.refused()
        link = zipfile.ZipInfo('notes/s.md')
        link.external_attr = (stat.S_IFLNK | 0o777) << 16
        self.archive([(link, b'x')], assets={'notes/s.md':dict(kind='notes',storage='packed')})
        self.refused()
        self.assertFalse((self.root/'outside.wav').exists())

    def test_invalid_data_future_version_and_limits(self):
        self.archive(format=2)
        with self.assertRaisesRegex(ValueError, songs.FUTURE):
            songs.open_song(self.path)
        self.s.doc['tempo'][0][1] = -40
        self.archive()
        self.refused()
        self.s.doc['tempo'][0][1] = 100
        self.s.save(self.path, backups=0)
        for key in ('MAX_ITEMS','MAX_BYTES','MAX_RATIO','MAX_JSON'):
            with patch.object(arc, key, 1):
                self.refused()

    def test_tamper_truncate_and_fake_lengths(self):
        self.s.save(self.path)
        good = self.path.read_bytes()
        for amount in (0, 1, 32, len(good)//2, len(good)-1):
            self.path.write_bytes(good[:amount])
            self.refused()
        for pos in (14, 18, 22, 33, good.index(b'PK\x01\x02')+24, len(good)-12):
            damaged = bytearray(good)
            damaged[pos] ^= 1
            self.path.write_bytes(damaged)
            self.refused()
        # Consistent false sizes in both directories must still be rejected.
        damaged = bytearray(good)
        for offset in (22, good.index(b'PK\x01\x02')+24):
            struct.pack_into('<I', damaged, offset, 5)
        self.path.write_bytes(damaged)
        self.refused()

    def test_network_and_outside_links_are_not_read_on_open(self):
        file = self.add_audio()
        for name in [r'\\example.invalid\share\a.wav', 'https' + '://example.invalid/t.wav',
                     '../outside.wav', str(file)]:
            row = dict(storage='external', kind='audio', path=name)
            self.archive(assets={self.src:row})
            with patch.object(songs, 'copy_media', side_effect=AssertionError('read')):
                with songs.open_song(self.path) as opened:
                    self.assertIn(self.src, opened.pending)
                    self.assertIn(self.src, opened.missing)
                    if name == str(file):
                        self.assertIn(songs.ABSOLUTE_WARNING, opened.warnings)
        self.archive(assets={self.src:dict(storage='external',kind='audio',path='run.exe')})
        self.refused()

    def test_missing_equipment_does_not_execute_anything(self):
        self.s.doc['tracks'][0].update(voice='dev_missing', fx=[dict(device='dev_other')])
        self.s.save(self.path)
        with patch('subprocess.Popen', side_effect=AssertionError('process')):
            with songs.open_song(self.path) as s:
                self.assertEqual(s.missing_devices, ['dev_missing','dev_other'])
                self.assertEqual(s.doc, self.s.doc)


if __name__ == '__main__':
    unittest.main()
