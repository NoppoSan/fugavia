"""Regression tests on a new score. No production project or recorded mix is needed."""
from pathlib import Path
from unittest import TestCase,skipUnless
import sys,tempfile,threading
from types import SimpleNamespace
from copy import deepcopy
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import library as lib,engine,equipment
from library import F,np
from desktop import live_voice as live, mix_bus as buses, mcp_edit, mcp_history, songfile
from desktop.live_import import fx
from scipy import signal
installed=set(live.NAMES)<=live.profiles.available()

class Mix(TestCase):
    def setUp(self):
        self.doc=lib.create('Live desk test')
        self.t=t=lib.track('MIDI',voice='lead')
        t.update(mode='midi',notes=[[0,.5,57,94,0]])
        self.doc['tracks']=[t]
        t['fx']=[fx('section_send',group=2,send=40)]
        self.doc['fx']=[fx('room_bus',decay=1.2),fx('section_bus',group=2)]
    def render(self,n=F,step=0,source=None):
        doc=source or self.doc
        with engine.Mixer(doc,devices=mcp_edit.playback_devices(doc)) as m:
            return np.concatenate([m.render(a,min(step or n,n-a))[0] for a in range(0,n,step or n)])
    def edit(self,name,**args):
        old=self.doc
        r=mcp_edit.prepare(dict(tool=name,arguments=args,doc=old,version=1,groups=[]))
        self.assertNotIn('refused',r,r.get('refused'))
        self.doc=r['doc'];self.t=self.doc['tracks'][0]
        self.assertEqual(mcp_history.reverse(self.doc,r['inverse']),old)
    def test_nonuniform_stream(self):
        gen=np.random.default_rng(8)
        x=gen.uniform(-.1,.1,(23500,2)).astype('f')
        ir=gen.uniform(-.005,.005,(16951,2)).astype('f')
        expected=np.pad(signal.oaconvolve(x,ir,axes=0),((512,0),(0,0)))[:len(x)]
        con=buses.Convolve(ir,512)
        y=np.concatenate([con(x[j:j+319]) for j in range(0,len(x),319)])
        np.testing.assert_allclose(y,expected,atol=2e-6)
    def test_seat_matrix_keeps_both_ears(self):
        gen=np.random.default_rng(11)
        ir=[gen.uniform(-.002,.002,(36000,2)).astype('f') for i in range(3)]
        inp={i:gen.uniform(-.12,.12,42000).astype('f') for i in range(3)}
        with patch.object(buses,'reflection',side_effect=lambda i:ir[i]):
            matrix=buses.SeatMatrix(inp)
        expected=sum(signal.oaconvolve(inp[i][:,None],ir[i],axes=0) for i in inp)
        y=np.vstack([matrix.render({i:x[a:a+2305] for i,x in inp.items()}) for a in range(0,42000,2305)])
        np.testing.assert_allclose(y,np.pad(expected,((2048,0),(0,0)))[:len(y)],atol=2e-6)
    def test_send_and_return_null(self):
        wet=self.render()
        np.testing.assert_allclose(wet,self.render(step=827),atol=3e-6)
        self.edit('set_device_param',track=self.t['id'],device='section_send',slot=0,param='send',value=0)
        dry=self.render()
        self.assertGreater(np.max(abs(wet-dry)),.00001)
        self.t['fx'][0]['params']['send']=40
        self.edit('set_device_param',track='master',device='room_bus',slot=0,param='bypass',value=1)
        np.testing.assert_array_equal(dry,self.render())
        self.edit('set_device_param',track='master',device='section_bus',slot=1,param='mute',value=1)
        self.assertEqual(np.max(abs(self.render())),0)
    def test_master_ceiling_and_alignment(self):
        early=self.render()
        self.doc['fx'].append(fx('mastering',glue=0,ceiling=-1.6))
        now=self.render()
        np.testing.assert_allclose(early,now,atol=4e-6)
        self.doc['fx'][-1]['params'].update(glue=16,trim=12,ceiling=-14)
        wet=self.render()
        self.assertLessEqual(float(abs(wet).max()),buses.db(-14)+.0001)
        np.testing.assert_allclose(self.render(step=819),wet,atol=4e-6)

    def test_curve_and_route_checks(self):
        self.edit('set_track',track='master',volume=-3,curve=[dict(beat=0,gain=0),dict(beat=2,gain=-7)])
        self.edit('set_track',track=self.t['id'],solo=True)
        self.edit('add_effect',track='master',device='section_bus')
        self.assertEqual(self.doc['fx'][-1]['params']['group'],1)
        self.assertRaises(ValueError,buses.validate,dict(fx=[fx('room_bus')]),False)
        self.assertRaises(ValueError,buses.validate,dict(fx=[fx('section_bus'),fx('section_bus')]),True)
    def test_no_sample_fallback(self):
        self.t['voice']='live_missing'
        with engine.Mixer(self.doc) as mix:
            self.assertTrue(mix.strips[0].missing_voice)
            self.assertFalse(mix.strips[0].raw(0, F).any())
            self.assertFalse(mix.render(0, F)[0].any())

    def test_prefetch_returns_immediately_in_score_order_and_cancels(self):
        stop=threading.Event(); first=threading.Event(); release=threading.Event()
        seen=[]
        def voice(a):
            v=object.__new__(live.Voice)
            v.dead=False
            v.queue=[(a,a+F,(a,)),(a+2*F,a+3*F,(a+2*F,))]
            def synth(seq):
                seen.append(seq)
                first.set()
                release.wait(2)
            v.synth=synth
            return SimpleNamespace(performance=v)
        worker=live.prime([voice(F),voice(1)],0,F*8,stop)
        try:
            self.assertTrue(first.wait(1))
            self.assertEqual(seen,[(1,)])
            self.assertTrue(worker.is_alive())
        finally:
            stop.set();release.set();worker.join(1)
        self.assertFalse(worker.is_alive())
        self.assertEqual(seen,[(1,)])
        self.assertIsNone(live.prime([voice(0)],0,F,stop))

    @skipUnless(installed,'local instrument pack')
    def test_chord_prefetch_is_dry_bounded_and_cursor_first(self):
        self.t.update(voice='live_bourdon',notes=[[i,1,45+i,87,0] for i in range(32)])
        self.doc['view']={'cur':12}
        muted=deepcopy(self.t);muted.update(mute=True,notes=[[12,1,29,93,0]])
        self.doc['tracks'].append(muted)
        stop=threading.Event()
        with patch.object(live,'_resonance') as capture:
            live.warm_resonators(self.doc,stop)
            self.assertEqual(len(capture.call_args_list),16)
            self.assertEqual(capture.call_args_list[0].args[1:],(57,12))
            self.assertNotIn(29,[r.args[1] for r in capture.call_args_list])
            stop.set();live.warm_resonators(self.doc,stop)
            self.assertEqual(capture.call_count,16)

    @skipUnless(installed,'local instrument pack')
    def test_bell_onset_not_pulled_into_previous_callback(self):
        self.t.update(voice='live_bourdon',notes=[[1,2,43,93,0]])
        tm=lib.Tempo(self.doc)
        v=live.Voice(self.t,tm,equipment.devices()['live_bourdon'])
        at=round(tm.sec(1)*F)
        with patch.object(v,'synth',return_value=(np.ones((8,2),'f'),at)) as snd:
            self.assertFalse(v.render(at-150,150).any())
            snd.assert_not_called()
            self.assertTrue(v.render(at,8).all())
            snd.assert_called_once()

    @skipUnless(installed,'local instrument pack')
    def test_native_bell_and_reference_agree_all_the_way_to_release(self):
        from desktop.orchestra import bronze
        if bronze._kernel()[0] is None:self.skipTest('native modes unavailable')
        args=(2,49,.95,.42,.65,.52)
        expected=bronze.bell(*args)
        self.assertIs(bronze.bell(*args),expected)
        with patch.object(bronze,'_kernel',return_value=(None,None)):
            old=bronze.bell.__wrapped__(*args)
        np.testing.assert_allclose(expected,old,atol=1e-5,rtol=1e-6)
        self.assertEqual(len(expected),17*F)
    @skipUnless(installed,'local instrument pack')
    def test_new_midi_note_articulation_move_velocity_silence(self):
        self.t['voice']='live_vln'
        self.t['notes']=[]
        self.edit('edit_notes',track=self.t['id'],operations=[dict(op='add',beat=.22,duration=.72,pitch=67,articulation='lead')])
        a=self.render()
        self.edit('edit_notes',track=self.t['id'],operations=[dict(op='update',index=0,pitch=76,duration=.49,articulation='hit')])
        self.assertEqual(self.t['phrasing'][0][:3],[.22,76,'hit'])
        b=self.render()
        self.assertGreater(np.max(abs(a-b)),.01)
        self.edit('edit_notes',track=self.t['id'],operations=[dict(op='velocity',index=0,velocity=28)])
        self.assertLess(np.linalg.norm(self.render()),np.linalg.norm(b)*.8)
        self.edit('edit_notes',track=self.t['id'],operations=[dict(op='delete',index=0)])
        self.assertEqual(self.t['phrasing'],[])
        self.assertEqual(np.max(abs(self.render())),0)
    @skipUnless(installed,'local instrument pack')
    def test_tower_off_is_direct_only(self):
        self.t['voice']='live_bourdon'
        self.t['fx']=[]
        dry=self.render()
        self.t['fx']=[fx('tower',mix=0)]
        np.testing.assert_array_equal(dry,self.render())
        self.edit('set_device_param',track=self.t['id'],device='tower',slot=0,param='mix',value=39)
        wet=self.render()
        self.assertGreater(np.max(abs(wet-dry)),.0001)
        self.edit('set_device_param',track=self.t['id'],device='live_bourdon',slot=-1,param='tierce',value=30)
        self.assertGreater(np.max(abs(self.render()-wet)),.001)
    @skipUnless(installed,'local instrument pack')
    def test_midi_monitor(self):
        from desktop.live import Voices
        v=Voices()
        v.feed('live_hps',144,61,100)
        self.assertGreater(np.max(abs(v.render(8192))),.0001)
        v.feed('live_hps',128,61,0)
        v.render(8192)
        self.assertFalse(v.keys)
        v.close()
    @skipUnless(installed,'local instrument pack')
    def test_release_once_and_extend_on_later_edits(self):
        self.t['voice']='live_hps'
        self.doc.update(scoreEnd=3)
        self.doc['fx'].append(fx('mastering'))
        with engine.Mixer(self.doc) as m:
            self.assertEqual(m.end,3)
            self.assertEqual(abs(m.render(3*F-200,200)[0][-1]).max(),0)
        self.t['notes'].append([9.,2.,76,98,0])
        with engine.Mixer(self.doc) as m:self.assertGreater(m.end,5.5)
        self.t['notes'].pop()
        self.doc['fx'][-1]['params']['scoreTail']=0
        with engine.Mixer(self.doc) as m:self.assertGreater(m.end,3)
    @skipUnless(installed,'local instrument pack')
    def test_amp_stream_and_reload(self):
        self.t['voice']='live_gtr'
        self.t['fx']=[fx('power_amp')]
        x=self.render()
        np.testing.assert_allclose(x,self.render(step=4021),atol=2e-5)
        self.t['fx'][0]['bypass']=True
        self.assertGreater(np.max(abs(x-self.render())),.0001)
        with tempfile.TemporaryDirectory() as folder:
            path=Path(folder).resolve()/'desk.fuga'
            with songfile.Song() as s:
                s.doc=self.doc
                s.doc['updated']=1700000000000
                with s.workspace():lib.write_notes(s.doc)
                s.save(path,backups=0)
            with songfile.open_song(path) as s,s.workspace():
                np.testing.assert_array_equal(self.render(),self.render(source=s.doc))
