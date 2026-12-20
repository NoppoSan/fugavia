"""Regression cases for the additional studio commands. No user song, external devices or live output."""
import sys
import unittest
from pathlib import Path
from copy import deepcopy
from unittest.mock import patch
import json, os, subprocess, time

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT))
import library as lib
import numpy as np
import soundfile as sf
from desktop import mcp_studio as studio, mcp_history, mcp_read
from test import resonance_test


class StudioEdits(unittest.TestCase):
    def setUp(self):
        self.row=lib.track("Short",voice="pno")
        self.row.update(notes=[[.41,.25,60,88,0],[1.625,.25,62,84,0]],
                        phrasing=[[.41,60,'',0,1,0]])
        self.doc=lib.create('QA')
        self.doc['tracks']=[self.row,lib.track('Other')]

    def execute(self,tool,**args):
        args.setdefault('version',3)
        return studio.prepare(dict(tool=tool,arguments=args,doc=self.doc,
                                   groups=args.pop('groups',[]),version=3))

    def test_di_assignment_adds_one_removable_amp_and_undo(self):
        import equipment
        db=equipment.devices()
        db['live_gtr']=dict(db['live_halo'])
        self.enterContext(patch.object(equipment,'devices',return_value=db))
        key=self.row['id']
        for target in ({'track':key},{}):
            r=self.execute('assign_instrument',instrument='live_gtr',**target)
            self.assertTrue(r['data']['ampAdded'])
            self.assertIn('アンプを追加',r['data']['message'])
            amp=dict(device='power_amp',params={},bypass=False)
            t=r['doc']['tracks'][0 if target else -1]
            self.assertEqual(t['fx'],[amp])
            self.assertEqual(mcp_history.reverse(r['doc'],r['inverse']),self.doc)
        self.row['fx']=[dict(amp,bypass=True)]
        r=self.execute('assign_instrument',instrument='live_gtr',track=key)
        self.assertNotIn('ampAdded',r['data'])
        self.assertEqual(r['doc']['tracks'][0]['fx'],self.row['fx'])
        self.doc=r['doc']
        self.doc['tracks'][0]['fx']=[]
        r=self.execute('track_options',track=key,instrument='live_gtr',pan=.25)
        self.assertEqual(r['doc']['tracks'][0]['fx'],[])
        self.assertNotIn('ampAdded',r['data'])

    def test_quantization_preserves_cue_and_bounds(self):
        key=self.row['id']
        g=dict(tracks=[key],kind='notes',locked=True,indices=[0],start=0,end=.9)
        r=self.execute('quantize_notes',track=key,indices=[0],step=.25,groups=[g])
        self.assertEqual(r['doc']['tracks'][0]['phrasing'][0][0],.5)
        self.assertEqual(r['indices']['0'],[0])
        self.assertEqual(mcp_history.reverse(r['doc'],r['inverse']),self.doc)
        for indices in ([1],[0,1],[-1]):
            self.assertIn('refused',self.execute('quantize_notes',track=key,indices=indices,step=.25,groups=[g]))
        g['end']=.7
        self.assertIn('refused',self.execute('quantize_notes',track=key,indices=[0],step=.25,groups=[g]))
        self.assertEqual(self.row['notes'][0][0],.41)

    def test_limits_and_outside_scope(self):
        key=self.row['id']
        g=dict(tracks=[key],kind='whole',locked=True)
        for method,args in [
            ('set_title',dict(title='X',groups=[g])),
            ('track_options',dict(order=2,groups=[g])),
            ('track_options',dict(pan=.3,version=2)),
            ('track_options',dict(eq=[1,2,16])),
            ('track_options',dict(color='#123')),
            ('track_options',dict(mode='audio')),
            ('track_action',dict(action='duplicate',groups=[g])),
            ('track_action',dict(action='overlay',source='other')),
            ('edit_rack',dict(action='add_region',device='lowcut',start=3,end=2)),
        ]:
            if method!='set_title':args['track']=key
            self.assertIn('refused',self.execute(method,**args),method)
        self.assertIn('data',self.execute('track_options',track=key,pan=.2,groups=[g]))
        self.assertEqual(self.row['pan'],0)

    def test_reordering_has_selective_inverse(self):
        r=self.execute('track_options',track=self.row['id'],name='New',order=2)
        doc=r['doc']
        doc['tracks'][0]['vol']=-5
        result=mcp_history.reverse(doc,r['inverse'])
        self.assertEqual(result['tracks'][0],self.row)
        self.assertEqual(result['tracks'][1]['vol'],-5)
        doc['tracks'].reverse()
        with self.assertRaises(ValueError):mcp_history.reverse(doc,r['inverse'])

    def test_clip_midi_across_range_boundary(self):
        self.doc.update(tempo=[[0,150],[1,180],[2,130]],markers=[[0,'outside'],[1.75,'inside']])
        self.row['cc']={'11':[[0,60],[2,80]]}
        selected=studio.midi_region(self.doc,1.75,2.25)
        self.assertEqual(selected['tempo'],[[0,180],[.25,130]])
        self.assertEqual(selected['markers'],[[0,'inside']])
        self.assertEqual(selected['tracks'][0]['notes'],[[0,.125,62,84,0]])
        self.assertEqual(selected['tracks'][0]['cc']['11'],[[0,60],[.25,80]])

    def test_preview_renders_key_pad_and_candidate(self):
        import output_win
        with patch.object(output_win,'Output') as output, patch('time.sleep'):
            sink=output.return_value
            sink.write.return_value=0
            for kind,pitch in [('tone',60),('key',60),('piano',60),('pad',36)]:
                studio.preview(dict(doc=self.doc,arguments=dict(kind=kind,pitch=pitch,velocity=64,eq=[1,-1,0])))
                self.assertGreater(float(np.max(abs(sink.write.call_args[0][0]))),0)
            self.assertEqual(sink.close.call_count,4)
        with self.assertRaises(mcp_read.Refused):
            studio.preview(dict(doc=self.doc,arguments=dict(kind='tone',pitch=60,instrument='unknownDevice')))


@unittest.skipUnless(os.name=='nt' and (ROOT/'Fugavia.exe').exists(),'Build Fugavia.exe before live protocol tests')
class StudioWire(unittest.TestCase):
    def setUp(self):
        self.case=case=resonance_test.ResonanceTests()
        case.setUp()
        self.addCleanup(case.doCleanups)
        t=np.arange(lib.F*2)/lib.F
        tone=np.sin(2*np.pi*440*t)*.085
        sf.write(case.mix,np.column_stack((tone,tone)),lib.F,subtype='FLOAT')
        case.m.update(voice='pno',automation=[[0,1,-3]],notes=[[.41,.7,60,65,0],[1.18,.3,63,52,0],[2.,1.25,50,82,0]])
        case.doc['references'][0]['stemIndex']=0
        case.files.apply('file-save',dict(path=str(case.file),doc=case.doc))
        case.before=case.file.read_bytes()
        self.proc=subprocess.Popen([str(ROOT/'Fugavia.exe'),'--mcp-file',str(case.file),'--draft',str(case.root/'Pair.fuga')],
            cwd=ROOT,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        self.addCleanup(self.close)
        self.counter=0
        self.rpc("initialize",dict(protocolVersion='2025-11-25',clientInfo=dict(name='Fixture',version='1.0'),capabilities={}))
        self.rpc("notifications/initialized",{},True)
        specs=self.rpc("tools/list",{})['tools']
        self.assertEqual(len(set(t['name'] for t in specs)),62)
        anchor=json.loads(self.rpc('resources/read',dict(uri='fugavia://anchor'))['contents'][0]['text'])
        self.assertTrue(self.call('confirm_anchor',version=anchor['version'],recite=anchor['recite'])['confirmed'])
        doc=self.call('get_project')
        self.version=doc['version']
        self.a,self.b=[t['id'] for t in doc['tracks']]

    def close(self):
        self.proc.stdin.close()
        self.proc.stdout.close()
        self.assertEqual(self.proc.wait(timeout=12),0)
        self.assertEqual(self.case.before,self.case.file.read_bytes())

    def rpc(self,method,p,notify=False):
        self.counter+=1
        req=dict(jsonrpc="2.0",method=method,params=p)
        if not notify:req["id"]=self.counter
        self.proc.stdin.write((json.dumps(req)+'\n').encode('utf8'))
        self.proc.stdin.flush()
        if notify:return
        while True:
            line=self.proc.stdout.readline()
            self.assertTrue(line,'relay closed')
            msg=json.loads(line)
            if msg.get('id')==self.counter:
                self.assertNotIn('error',msg)
                return msg['result']

    def call(self,tool_name,**kwargs):
        data=self.rpc("tools/call",dict(name=tool_name,arguments=kwargs))
        if data.get("isError"):raise ValueError(tool_name+': '+data['content'][0]['text'])
        return data["structuredContent"]

    def put(self,tool,**args):
        result=self.call(tool,version=self.version,**args)
        self.version=result['version']
        return result

    def refuse(self,tool,**args):
        with self.assertRaises(ValueError):self.put(tool,**args)

    def test_changes(self):
        a,b,case=self.a,self.b,self.case
        put,call,refuse=self.put,self.call,self.refuse
        assert call("studio_state")['track'] in [a,b]
        put("set_title",title="Test B")
        put("set_brief",purpose="test",avoid="grey",keep="notes",progress="begin")
        assert call("studio_state")['brief']['purpose']=='test'
        put("track_options",track=b,order=1,name="Keys",pan=-.25,color="#117799",eq=[-2,0,4],expressive=True)
        state=call('studio_state')
        assert state['tracks'][0]['id']==b and state['tracks'][0]['color']=="#117799"
        log=call('get_edit_history')['entries']
        assert log[0]['reversible']
        put("edit_history",action="jump",entry=log[0]['entry'])
        put("edit_history",action="revert",entry=log[0]['entry'])
        assert call('studio_state')['tracks'][0]['id']==a
        put('edit_history',action='undo')
        assert call('studio_state')['tracks'][0]['id']==b
        put('edit_history',action='redo')
        assert call('studio_state')['tracks'][0]['id']==a
        put('quantize_notes',track=b,step=.25,start=0,end=2)
        self.assertEqual(call('get_notes',track=b,start=0,end=2)['notes'][0]['beat'],.5)
        put('track_action',action='reset_gain',track=b)
        c=put('track_action',action='duplicate',track=b)['track']
        put('track_action',action='overlay',track=c,source=a)
        assert call('get_clips',track=c)['total']==1
        put('track_options',track=c,mode='midi')
        put('assign_instrument',track=c,instrument='vln',eq=[2,0,0])
        put('track_action',action='freeze',track=c)
        assert call('get_clips',track=c)['total']==1
        put('track_action',action='infer',track=a,start=0,end=3)
        assert len(call('get_project')['tracks'])==4
        put('edit_history',action='original')
        assert len(call('get_project')['tracks'])==2
        put('set_title',title='Example')
        put('edit_history',action='saved')
        assert call('studio_state')['title']!='Example'
    def test_clips(self):
        a,b,case=self.a,self.b,self.case
        put,call,refuse=self.put,self.call,self.refuse
        get=lambda:call('get_clips',track=a)['clips']
        cid=get()[0]['id']
        def clip(op,**x):return put('edit_clip',track=a,clip=cid,action=op,**x)
        clip('set',at=0,offset=.1,length=1.8,fade_in=.025,fade_out=.08,gain=-6)
        assert get()[0]['gain']==-6
        assert clip('reverse')['reverse']
        right=clip('split',beat=1)['clip']
        rows=get()
        assert len(rows)==2 and rows[0]['start']>rows[1]['start'] and abs(sum(c['len'] for c in rows)-1.8)<.00001
        clip('duplicate');assert len(get())==3
        clip('delete');assert len(get())==2
        put('add_effect',track=b,device='lowcut')
        def fx(action,**x):return put('edit_rack',track=b,device='lowcut',action=action,**x)
        assert fx('add_region',start=.5,end=2)['slot']==1
        assert fx('earlier',slot=1)['slot']==0
        assert fx('later',slot=0)['slot']==1
        assert fx('whole',slot=1)['range'] is None
        assert fx('region',slot=1,start=1,end=3)['range']==[1,3]
        refuse('edit_rack',track=b,device='lowcut',slot=1,action='later')
        refuse('edit_clip',track=a,clip=right,action='set',offset=1000)
        refuse('set_title',title='Test',path='bogus')
        refuse('save_song',action='save')
        refuse('create_sound',kind='sampler',name='Synthetic')
        refuse('create_sound',kind='harmonics',name='Synthetic',track=a,start=0,end=1)
        refuse('save_guide',format='png')
        refuse('cancel_process')
        refuse('keep_midi_take')
        put('save_song',action='copy')
        assert (case.root/'Pair.fuga').exists()
        refuse('save_song',action='save_as')
    def test_selection(self):
        a,b,case=self.a,self.b,self.case
        put,call,refuse=self.put,self.call,self.refuse
        assert put('select_track',track=b,panel='notes')['track']==b
        put('set_analysis_scope',scope='all')
        whole=call('search_techniques',query='',scope='whole',offset=0)
        assert 'total' in whole
        result=put('set_scope',target='pick',edit=[b],reference=[a],span='bars',first=1,last=2)
        assert result['span']=='bars' and result['tracks'][0]['role']=='reference'
        result=put('set_scope',target='pick',edit=[b],reference=[],span='whole')
        assert result['tracks'][0]['role']=='excluded'
        result=put('set_scope',target='active',track=b,span='notes',indices=[0,1])
        assert call('get_selection')['groups'][0]['kind']=='notes'
        result=put('set_scope',target='all',span='range',start=.2,end=1.8,fx_selection=True)
        assert result['selectedOnly'] and result['end']==1.8
        put('add_effect',track=b,device='lowcut')
        self.assertEqual(call('studio_state')['tracks'][1]['fx'][0]['range'],[.2,1.8])
        put('set_analysis_scope',scope='track',track=b)
        assert 'items' in call('search_techniques',scope='selection',group='',query='test',track=b)
        put('listen_pattern',action='select',start=.4,end=1.5)
        refuse('set_scope',target='pick',edit=[b],reference=[b])
        refuse('set_scope',span='bars',first=2,last=1)
        assert call('studio_state')['start']==.4
    def test_playback(self):
        a,b,case=self.a,self.b,self.case
        put,call,refuse=self.put,self.call,self.refuse
        for key in (a,b):put('set_track',track=key,mute=True)
        def ctl(action,**kw):return put('transport',action=action,**kw)
        ctl('metronome',enabled=False)
        ctl('loop',enabled=True,start=.1,end=3)
        assert ctl('play')['playing']
        time.sleep(.12)
        assert not ctl('pause')['playing']
        ctl('resume')
        ctl('pause')
        assert ctl('seek',beat=.25)['cursor']==.25
        ctl('loop',enabled=False)
        for act in ('once','loop'):
            put('listen_pattern',action=act,start=0,end=1,track=a)
            ctl('pause')
        for side in ('original','current','stop'):
            put('audition_original',side=side)
        assert ctl('home')['cursor']==0
        assert ctl('metronome',enabled=True)['metronome']
        ctl('metronome',enabled=False)
    def test_cancel_from_same_connection(self):
        result=self.put('export_song',format='wav',start=0,end=500,background=True)
        self.assertEqual(result['job']['state'],'running')
        self.assertTrue(self.put('cancel_process')['cancelling'])
        for _ in range(160):
            state=self.call('studio_state')
            if not state['processing']:break
            time.sleep(.08)
        self.assertEqual(state['job']['state'],'cancelled')
        self.assertFalse((self.case.root/'Pair.wav').exists())

    def test_outputs(self):
        a,b,case=self.a,self.b,self.case
        put,call,refuse=self.put,self.call,self.refuse
        assert call('measure_rebuild')['parts'][0]['stemIndex']==0
        data=call('match_timbre',track=a,start=0,end=3)
        assert len(data['candidates'])>0
        c=data['candidates'][0]
        assert put('refresh_sounds',instrument=c['key'])['instrument']==c['key']
        put('assign_instrument',track=b,instrument=c['key'],eq=c['eq'])
        put('export_song',format='pair',start=.1,end=2)
        assert all((case.root/('Pair.'+ext)).is_file() for ext in ['wav','mid','m4a'])
        put('export_song',format='flac')
        refuse('export_song',format='flac')
        put('save_song',action='save_as')
        assert call('get_project')['file']=='Pair.fuga'
