"""Use local fixtures only, including the abrupt-exit recovery test."""
import os
from pathlib import Path
import subprocess
import sys
import tempfile
import time
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import library as lib
from desktop.song_session import WindowsFiles, KEEP


class Files(unittest.TestCase):
    def setUp(self):
        self.root=Path(self.enterContext(tempfile.TemporaryDirectory())).resolve()
        self.enterContext(patch.object(lib,'PROJECTS',self.root/'legacy'))
        self.files=WindowsFiles(self.root)
        self.addCleanup(self.files.release)
        self.call=self.files.apply
        self.path=self.root/'session.fuga'

    def test_new_save_copy_reload_and_recent(self):
        new=self.call('file-new',{})
        p=new['doc']
        self.assertFalse(new['path'])
        self.assertFalse(lib.current(p['id']).exists())
        for i in range(11):
            self.call('file-save',dict(doc=p,path=self.root/(str(i)+'.fuga')))
        self.assertEqual(len(self.call('file-list',{})['recent']),10)
        copy=self.call('file-save',dict(doc=p,path=self.path,action='copy'))
        self.assertNotEqual(copy['path'],str(self.path))
        loaded=self.call('file-open',dict(path=self.path))
        self.assertEqual(loaded['doc'],p)
        self.call('file-settings',dict(backups=2))
        self.call('file-save',dict(doc=dict(p,title='Saved')))
        self.assertTrue(Path(str(self.path)+'1').exists())
        self.path.write_bytes(b'changed')
        with self.assertRaises(ValueError):self.call('file-save',dict(doc=p))
        self.assertEqual(self.path.read_bytes(),b'changed')
        with self.assertRaises(ValueError):self.call('file-open',dict(path=self.path))

    def test_crash_and_expiry(self):
        # A fresh process writes the recovery and exits before normal shutdown.
        code="""import os,sys
from pathlib import Path
from desktop.song_session import WindowsFiles
import library as lib
import numpy as np,soundfile as sf
root=Path(sys.argv[1])
files=WindowsFiles(root)
p=files.apply('file-new',{})['doc']
files.apply('file-save',dict(doc=p,path=root/'session.fuga'))
sf.write(lib.media(p['id'],'audio/s.wav'),np.zeros(100),lib.F)
p['tracks']=[lib.track('Take',src='audio/s.wav',dur=100/lib.F)]
files.apply('file-recover',dict(doc=p,dirty=True))
os._exit(17)
"""
        result=subprocess.run([sys.executable,'-B','-c',code,str(self.root)],cwd=lib.APP,timeout=40)
        self.assertEqual(result.returncode,17)
        record=self.files.entries()[0]
        self.assertTrue(record['newer'])
        p=self.call('file-restore',dict(id=record['id']))['doc']
        self.assertEqual(len(p['tracks']),1)
        self.assertTrue(lib.media(p['id'],'audio/s.wav').is_file())
        self.call('file-recover',dict(doc=p,last=True,dirty=False))
        expired=self.files.cache/record['id']/'recovery.json'
        os.utime(expired,(time.time()-KEEP-1,)*2)
        self.assertEqual(len(self.files.entries()),1)
        self.assertFalse(expired.exists())
        self.assertTrue(self.files.entries()[0]['last'])
        self.assertFalse(self.call('file-open',dict(path=self.path))['doc']['tracks'])

    def test_baseline(self):
        p=self.call('file-new',{})['doc']
        self.assertIsNone(self.files.baseline(p))
        self.assertEqual(self.files.baseline(p,True),p)
        self.assertEqual(self.files.baseline(dict(p,title='Other'),True),p)
        self.call('file-save',dict(doc=p,path=self.path))
        v=dict(p,title='Saved')
        self.call('file-save',dict(doc=v))
        self.assertEqual(self.files.baseline(v),v)
        blank=lib.create('Blank')
        before=list(self.root.rglob('*'))
        self.call('file-activate',dict(doc=blank))
        self.assertEqual(before,list(self.root.rglob('*')))
        self.assertIsNone(self.files.baseline(blank))
        self.assertEqual(self.files.baseline(blank,True),blank)
        self.assertEqual(self.call('file-activate',dict(doc=v))['path'],str(self.path))
        self.assertEqual(self.files.baseline(v),v)

    def test_legacy_is_read_only(self):
        old=lib.create('Legacy')
        lib.save(old,True,True)
        source=lib.current(old['id'])
        before=source.read_bytes()
        self.call('file-new',{})
        self.assertEqual(self.call('file-legacy',{})['items'][0]['id'],old['id'])
        result=self.call('file-convert',dict(id=old['id'],path=self.path))
        self.assertEqual(result['doc'],old)
        self.assertEqual(source.read_bytes(),before)
