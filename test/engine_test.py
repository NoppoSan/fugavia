"""Run without network or microphone. Never save into projects/."""
import sys,tempfile,unittest,io
from pathlib import Path
from unittest.mock import patch
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import studio,library,engine
from studio import *
class Checks(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory(prefix='fugavia-')
        self.addCleanup(self.tmp.cleanup)
        for mod in (library,engine,studio):
            before=mod.PROJECTS
            mod.PROJECTS=Path(self.tmp.name).resolve()
            self.addCleanup(setattr,mod,'PROJECTS',before)
        self.p=routes('new',{'title':'Arcs','bpm':120})
        t=track('Strings',1,'vln')
        t['notes']=[[0,2,60,102,0],[3,1.25,67,86,0]]
        self.p['tracks']=[t]
        self.t=t
    def test_offline_application_boundary(self):
        import ast
        root=Path(__file__).resolve().parents[1]
        config=json.loads((root/'runtime.example.json').read_text('utf8'))
        self.assertEqual(set(config),{'python','library'})
        for file in ('studio.py','desktop/bridge.py','desktop/actions.py','desktop/composition.py',
                     'desktop/arranger.py','desktop/guided.py','desktop/requests_win.py'):
            nodes=ast.walk(ast.parse((root/file).read_text('utf8')))
            for node in nodes:
                if isinstance(node,ast.Import):
                    self.assertNotIn('subprocess',[a.name for a in node.names],file)
                if isinstance(node,ast.ImportFrom):
                    self.assertNotEqual(node.module,'subprocess',file)
        from desktop import bridge
        with patch.object(library,'summary',side_effect=AssertionError('unexpected legacy scan')):
            self.assertEqual(bridge.cmd('init',{})['projects'],[])
    def test_ab_transport_and_fade(self):
        from desktop import bridge
        class Signal:
            def __init__(self,bias=0):self.bias=bias
            def render(self,at,n):
                samples=np.arange(at,at+n,dtype='f')[:,None]/100000+self.bias
                return np.repeat(samples,2,axis=1),{}
        ctrl=bridge.Playback(dict(serial=4))
        pair=bridge.Pair(Signal(),Signal(1),ctrl)
        blocks=pair.render(2000,5954,ctrl)
        self.assertEqual(next(blocks)[0],2000)
        ctrl.switch(dict(serial=3,side=True))
        self.assertFalse(ctrl.side)
        ctrl.switch(dict(serial=4,side=True))
        at,buf,_=next(blocks)
        self.assertEqual(at,3024)
        delta=buf[:,0]-np.arange(at,at+len(buf))/100000
        np.testing.assert_allclose(delta,np.minimum(1,np.arange(1,len(buf)+1)/pair.fade),atol=2e-7)
        self.assertEqual([x for x,_,_ in blocks],[4048,5072,6096,7120])
        ctrl.switch(dict(serial=4,side=False))
        parts=[next(pair.render(800,97,ctrl))[1] for _ in range(5)]
        gain=np.concatenate(parts)[:,0]-np.tile(np.arange(800,897)/100000,5)
        np.testing.assert_allclose(gain,np.maximum(0,1-np.arange(1,486)/pair.fade),atol=3e-7)
        ctrl.set()
        self.assertFalse(list(pair.render(0,300,ctrl)))
    def test_ab_equal_signals_continuous(self):
        from desktop import bridge
        ctrl=bridge.Playback(dict(serial=1))
        with Mixer(self.p) as a,Mixer(self.p) as b,Mixer(self.p) as ref:
            pair=bridge.Pair(a,b,ctrl)
            for i in range(6):
                start=i*4280
                dry=ref.render(start,4280)[0]
                ctrl.switch(dict(serial=1,side=i%2))
                blocks=list(pair.render(start,4280,ctrl))
                np.testing.assert_allclose(np.concatenate([data for _,data,_ in blocks]),dry,atol=1e-6)
                self.assertEqual([at-start for at,_,_ in blocks],[0,1024,2048,3072,4096])
    def test_one_output_for_short_loop_and_change(self):
        from desktop import bridge
        x=dict(serial=8,doc=self.p,proposal=self.p,a=1,b=1.009,at=1,loop=True)
        ctrl=bridge.Playback(x)
        writes=[]
        def write(audio,repeat):
            writes.append((len(audio),repeat))
            ctrl.switch(dict(serial=8,side=len(writes)%2))
            if len(writes)>=5:ctrl.set()
            return 0
        with patch.object(bridge.output_win,'Output') as output,patch.object(bridge,'emit') as event:
            output.return_value.write.side_effect=write
            bridge.run_play(x,ctrl)
            self.assertEqual(output.call_count,1)
            self.assertEqual(output.return_value.close.call_count,1)
            self.assertEqual(len(writes),5)
            self.assertTrue(all(n==round(1.009*F/2)-round(F/2) and r>1 for n,r in writes))
            self.assertTrue(all(c.kwargs['event']=='meter' and abs(c.kwargs['beat']-1)<.0001 for c in event.call_args_list))
    def test_tracks_cc(self):
        p=self.p; t=self.t
        t['cc']={'11':[[0,12],[1,104],[2,66]],'1':[[0,56]],'64':[[1,127],[2.2,0]]}
        raw=export_midi(p)
        imported=ingest(p['id'],'test.mid',raw)
        self.assertEqual(imported['tracks'][0]['cc'],t['cc'])
        mx=Mixer(p)
        x=mx.render(0,3*F)[0]
        y=np.concatenate([mx.render(0,5054)[0],mx.render(5054,3*F-5054)[0]])
        self.assertTrue(np.allclose(x,y,atol=1e-5))
        self.assertGreater(abs(x).max(),.01)
        for kind in ['wav','flac']:
            result=routes('export',dict(doc=p,kind=kind,region=[0,2]))
            z,sr=sf.read(result['path'])
            self.assertEqual(sr,F);self.assertTrue(np.allclose(z,x[:F],atol=1e-6))
        self.assertTrue(np.all(Mixer({**p,'tracks':[{**t,'mute':True}]}).render(0,F)[0]==0))
    def test_media(self):
        p=self.p;i=p['id']
        buf=io.BytesIO()
        sf.write(buf,.4*np.sin(np.arange(48000)*2*np.pi*440/48000),48000,format='WAV')
        t=ingest(i,'one.wav',buf.getvalue())['tracks'][0]
        other=ingest(i,'two.wav',buf.getvalue())['tracks'][0]
        self.assertEqual(t['clips'][0]['src'],other['clips'][0]['src'])
        self.assertEqual(brief(i)['audio'][0],1)
        p['tracks']=[t]
        self.assertEqual(pitch_estimate(p,t['id'],0,2)[0][2],69)
        self.assertGreater(len(peak_data(i,t['clips'][0]['src'])),30)
        t['automation']=[[0,2,-12]]
        self.assertLess(abs(Mixer(p).render(1150,F//2)[0]).max(),.12)
        ref=fork_doc(p,'copy');self.assertNotEqual(ref['id'],p['id'])
        self.assertTrue(media(ref['id'],t['clips'][0]['src']).exists())
        for key in ['../notes/a','audio/../project.json','audio/..','audio/C:','notes/quiet.wav']:
            with self.assertRaises(ValueError):media(i,key)
    def test_save(self):
        p=self.p;i=p['id'];old=read(i)
        save(p,True)
        self.assertGreaterEqual(len(versions(i)),2)
        self.assertTrue(inside(i,'notes','トラックと編集履歴_自動生成.txt').is_file())
        with self.assertRaises(Conflict):save(old)
        self.assertEqual(read(i)['tracks'][0]['name'],'Strings')
        self.assertEqual(routes('backup',dict(id=i,version=versions(i)[-1]))['rev'],p['rev'])
