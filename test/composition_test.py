import sys,tempfile,unittest
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import library as lib
from desktop import composition as c


class MidiImport(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(lib,'PROJECTS',self.root/'projects'))

    def test_midi_failure_does_not_create_files(self):
        f=self.root/'broken.mid'
        before=set(lib.PROJECTS.rglob('*'))
        for raw in (b'MThd',b'MThd'+bytes(18),lib.export_midi(lib.create('Empty',120))):
            f.write_bytes(raw)
            with self.assertRaises(ValueError):c.from_midi(f)
            self.assertEqual(f.read_bytes(),raw)
            self.assertEqual(set(lib.PROJECTS.rglob('*')),before)
    def test_midi_import(self):
        p=lib.create('Source',144,(3,4))
        a=lib.track('Violin',0,'vln');b=lib.track('Cello',1,'vc')
        a['notes']=[[0,2,65,72,0]];b['notes']=[[0,2,49,88,1]]
        p['tracks']=[a,b]
        data=lib.export_midi(p);f=self.root/'import.mid';f.write_bytes(data)
        result=c.from_midi(f)
        self.assertEqual(result['meter'],[3,4])
        self.assertAlmostEqual(result['tempo'][0][1],144,places=3)
        self.assertEqual([t['name'] for t in result['tracks']],['Violin','Cello'])
        self.assertEqual([t['voice'] for t in result['tracks']],['vln','vc'])
        self.assertEqual(f.read_bytes(),data)
        self.assertNotEqual(result['id'],p['id'])
        self.assertEqual(len(lib.read(result['id'])['tracks']),2)
