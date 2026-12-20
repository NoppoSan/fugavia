import sys
import wave
import io
import time
import unittest
from unittest.mock import patch
from pathlib import Path
import numpy as np
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop import live
from desktop import recorder

class MonitorTests(unittest.TestCase):
    def test_mono_and_stereo_format_and_source_change(self):
        for count in (1,2):
            fmt=recorder.pcm(count)
            self.assertEqual((fmt.channels,fmt.rate,fmt.avg,fmt.block),(count,44100,88200*count,count*2))
            data=np.arange(4096*count,dtype='int16').tobytes()
            with wave.open(io.BytesIO(recorder.wav(data,count)),'rb') as f:
                self.assertEqual(f.getnchannels(),count)
                self.assertEqual(f.getnframes(),4096)
                self.assertEqual(f.readframes(4096),data)
        with patch.object(recorder,'inputs',return_value=[dict(index=2,name='Virtual cable')]):
            with self.assertRaises(ValueError):recorder.Recording(2,2,'Disconnected')
            with self.assertRaises(ValueError):recorder.Recording(1,2,'Virtual cable')
        for invalid in (0,True,3,1.0):
            with self.assertRaises(ValueError):recorder.pcm(invalid)

    def tearDown(self):
        live.command({'stop':True})

    def test_chord_pedal_release_and_expression(self):
        v=live.Voices()
        for n in (48,52,55):v.feed('ep',144,n,90)
        v.feed('ep',176,64,127)
        a=v.render(1000)
        self.assertTrue(a.dtype==np.float32 and a.shape==(1000,2))
        self.assertGreater(np.max(abs(a)),.05)
        for n in (48,52,55):v.feed('ep',144,n,0)
        self.assertGreater(np.max(abs(v.render(5000))),.01)
        v.feed('ep',176,11,0)
        self.assertFalse(v.render(120).any())
        v.feed('ep',176,64,0)
        self.assertEqual(len(v.keys),3)
        v.render(live.TAIL+1)
        self.assertFalse(v.keys)

    def test_all_builtin_instruments(self):
        for voice in live.engine.VOICES:
            v=live.Voices()
            v.feed(voice,144,60,110)
            block=v.render(3072)
            self.assertTrue(np.isfinite(block).all(),voice)
            self.assertTrue((abs(block)<1).all(),voice)
            self.assertGreater(np.max(abs(block)),.0001,voice)

    def test_overlaps_pads_and_limit(self):
        v=live.Voices()
        for code in (144,144,145):v.feed('saw',code,50,86)
        v.feed('saw',128,50,0)
        v.render(live.TAIL+1)
        self.assertEqual([x['ch'] for x in v.keys],[0,1])
        v.feed('clubkit',153,36,110)
        v.feed('clubkit',137,36,0)
        self.assertIsNone(v.keys[-1]['tail'])
        for i in range(64):v.feed('pno',144,i,90)
        self.assertEqual(len(v.keys),live.CAP)

    def test_no_output_for_unknown_messages(self):
        for msg in ([240,1,0],[176,100,0],[192,2,3],[128,128,0],[144,0,-1],None,[144,0],[144,1,True]):
            with self.assertRaises(ValueError):live.command(dict(voice='pno',msg=msg))
        with self.assertRaises(ValueError):live.command(dict(voice='plugin',msg=[144,48,120]))
        self.assertIsNone(live.session)

    def test_async_port_and_shutdown(self):
        signal=[]
        class Speaker:
            def write(self,y):
                signal.append(np.max(abs(y)))
                time.sleep(.001)
                return 512
            def close(self):signal.append('closed')
        with patch.object(live.output_win,'Output',Speaker):
            live.command(dict(voice='acid',msg=[144,60,105]))
            for _ in range(100):
                if signal:break
                time.sleep(.01)
            live.command(dict(voice='acid',msg=[128,60,0]))
            live.command({'stop':True})
            self.assertGreater(signal[0],0)
            self.assertEqual(signal[-1],'closed')
            self.assertIsNone(live.session)
