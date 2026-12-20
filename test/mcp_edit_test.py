"""M2 operations. Every test uses its own synthetic project and no external service."""
import copy
import sys
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import library as lib
from desktop import mcp_edit as m
from desktop import mcp_read


def note(kind, ix=1, **kwargs):
    return dict(op=kind,index=ix,**kwargs)


class DirectEdit(unittest.TestCase):
    def setUp(self):
        directory = tempfile.TemporaryDirectory()
        self.addCleanup(directory.cleanup)
        temp = patch.object(lib,'PROJECTS',Path(directory.name).resolve())
        temp.start()
        self.addCleanup(temp.stop)
        self.doc = lib.create('Fixture')
        t = lib.track('T1',voice='lead')
        t['notes'] = [[0,1.25,60,91,0],[1,1,64,92,0],[1.5,.25,62,80,0],[2,.5,70,87,0]]
        self.t = t
        self.doc['tracks'] = [t,lib.track('T2',voice='pad')]
        self.id = t['id']
        self.locks = []
        self.g = dict(kind='range',tracks=[self.id],locked=True,start=1,end=2)
        lib.save(self.doc,first=True)
        self.before = lib.dump(self.doc)
        self.path = lib.current(self.doc['id'])

    def call(self, tool, **kwargs):
        return m.prepare(dict(tool=tool,arguments=kwargs,doc=self.doc,groups=self.locks,version=3))

    def deny(self, tool, **kwargs):
        answer=self.call(tool,**kwargs)
        self.assertIn('refused',answer,(tool,kwargs))
        self.assertEqual(self.before,lib.dump(self.doc))
        self.assertEqual(self.before,self.path.read_bytes())

    def mutate(self, tool, **kwargs):
        reply=self.call(tool,**kwargs)
        self.assertIn('doc',reply,(tool,reply))
        self.assertEqual(self.before,lib.dump(self.doc))
        self.assertEqual(self.before,self.path.read_bytes())
        return reply['doc']

    def test_selective_history(self):
        from desktop.mcp_history import reverse
        a=self.call('edit_notes',track=self.id,operations=[note('velocity',0,velocity=80)])
        after=a['doc']
        after['tracks'][0].update(vol=-17)
        after['tracks'][0]['notes'][1][2]=50
        prior=reverse(after,a['inverse'])
        self.assertEqual(prior['tracks'][0]['vol'],-17)
        self.assertEqual(prior['tracks'][0]['notes'][1][2],50)
        self.assertEqual(prior['tracks'][0]['notes'][0][3],91)
        after['tracks'][0]['notes'][0][3]=81
        with self.assertRaises(ValueError):reverse(after,a['inverse'])

    def test_performance(self):
        args=dict(track=self.id,start=1,end=2,step=.125,pitch=46,leap=26,layer=12,
                  velocity_jitter=13,timing_jitter=.003,seed=4)
        self.locks=[self.g]
        t=self.mutate('apply_performance',**args)['tracks'][0]
        self.assertEqual(len(t['notes']),20)
        self.assertEqual(t,self.mutate('apply_performance',**args)['tracks'][0])
        self.assertIn(84,[n[2] for n in t['notes']])
        self.deny('apply_performance',**dict(args,end=3))
        self.deny('apply_performance',**dict(args,layer=82))
        self.locks=[dict(self.g,pitch=[40,75])]
        self.deny('apply_performance',**args)
        self.mutate('apply_performance',track=self.id,start=1,end=2,velocity_jitter=8)

    def test_parts(self):
        import numpy as np, soundfile as sf
        ref=lib.media(self.doc['id'],'audio/ref.flac')
        self.doc['references']=[dict(src='audio/ref.flac',stemIndex=1)]
        self.t.update(sourceRole='notes',stemIndex=1)
        state=dict(doc=self.doc,version=1,epoch='e',groups=[],length=4)
        def compare(**args):
            return mcp_read.query(dict(state=state,tool='compare_parts',arguments=args))
        a=dict(start=1,end=2,stem=1)
        self.assertEqual(compare(**a)['data']['parts'][0]['status'],'missing')
        sf.write(ref,np.r_[np.ones(lib.F//2)*.01,np.zeros(lib.F//2)],lib.F)
        self.assertEqual(compare(**a)['data']['parts'][0]['status'],'reference_silent')
        row=compare(start=0,end=1,stem=1)['data']['parts'][0]
        self.assertEqual(row['status'],'measured')
        self.assertIn('bands',row)
        for invalid in [dict(a,stem=3),dict(a,stem=True),dict(a,end=300),dict(a,path='x')]:
            self.assertIn('refused',compare(**invalid))

    def test_lifetime_and_comparison(self):
        updated=self.mutate('set_track',track=self.id,volume=-8)
        lib.save(updated)
        loaded=lib.read(self.doc['id'])
        state=dict(doc=loaded,original=self.doc,version=3,epoch='demo',groups=[],length=2.5)
        data=mcp_read.query(dict(state=state,tool='compare',arguments=dict(track=self.id)))
        self.assertAlmostEqual(data['data']['levelDb'],-8,places=4)

    def test_edit_batch_uses_preimage_indices_and_is_atomic(self):
        ops=[note('velocity',0,velocity=71),note('move',1,beat=3,pitch=68),
             note('resize',2,duration=.125),note('delete',3),
             dict(op='add',beat=4,duration=.5,pitch=69,velocity=92)]
        t=self.mutate('edit_notes',track=self.id,operations=ops,version=3)['tracks'][0]
        self.assertEqual(t['notes'],[[0,1.25,60,71,0],[1.5,.125,62,80,0],[3,1,68,92,0],[4,.5,69,92,0]])
        for extra in (note('delete',0),note('delete',99),note('delete',True),dict(op='add',beat=5,duration=0,pitch=55)):
            self.deny('edit_notes',track=self.id,operations=ops+[extra])
        self.deny('edit_notes',track=self.id,operations=ops,version=2)
        self.deny('edit_notes',track=self.id,operations=[dict(op='add',beat=i,duration=1,pitch=60) for i in range(257)])
        self.deny('edit_notes',track=self.id,operations=[note('move',beat=2048)])

    def test_range_and_pitch_locks_check_before_and_after(self):
        self.locks=[dict(self.g,kind='pitch',pitch=[62,66])]
        good=note('update',beat=1.25,duration=.75,pitch=65)
        self.mutate('edit_notes',track=self.id,operations=[good])
        for op in (note('delete',0),note('delete',3),note('move',0,beat=1),note('move',beat=.75),
                   note('resize',duration=1.001),note('move',pitch=61),note('move',pitch=67),
                   dict(op='add',beat=1.75,duration=.5,pitch=65),dict(op='add',beat=2,duration=.25,pitch=65)):
            self.deny('edit_notes',track=self.id,operations=[op])
        self.deny('edit_notes',track=self.id,operations=[good,note('delete',3)])
        self.deny('edit_notes',track=self.doc['tracks'][1]['id'],operations=[dict(op='add',beat=1,duration=.25,pitch=65)])
        self.locks.append(dict(self.g,start=4,end=5))
        self.deny('edit_notes',track=self.id,operations=[note('move',beat=4)])
        self.mutate('edit_notes',track=self.id,operations=[good,dict(op='add',beat=4,duration=.25,pitch=65)])

    def test_sparse_locked_indices_and_stale(self):
        self.locks=[dict(self.g,kind='notes',indices=[1])]
        self.deny('edit_notes',track=self.id,operations=[note('delete',2)])
        self.deny('edit_notes',track=self.id,operations=[dict(op='add',beat=1.5,duration=.25,pitch=60)])
        result=self.call('edit_notes',track=self.id,operations=[note('update',beat=1.75,duration=.25)])
        self.assertEqual(result['indices'],{'0':[2]})
        self.locks[0]['stale']=True
        self.deny('edit_notes',track=self.id,operations=[note('delete',1)])

    def test_non_note_tools_cannot_escape_locks(self):
        self.locks=[self.g]
        for tool,args in (('add_track',dict(name='New',instrument='lead')),('remove_track',dict(track=self.id)),
                          ('set_track',dict(track=self.id,volume=-5)),('set_markers',dict(markers=[])),
                          ('new_project',dict(title='new')),('set_tempo',dict(bpm=142)),
                          ('add_effect',dict(track=self.id,device='hall')),('add_effect',dict(track='master',device='hall'))):
            self.deny(tool,**args)
        self.locks=[dict(self.g,kind='whole',start=0,end=2.5)]
        self.mutate('set_track',track=self.id,volume=-6)
        self.deny('remove_track',track=self.doc['tracks'][1]['id'])
        self.locks=[dict(self.g,kind='master',tracks=[])]
        self.mutate('add_effect',track='master',device='hall')
        self.deny('set_track',track=self.id,volume=-4)

    def test_device_registration_and_parameter_lock(self):
        self.doc=self.mutate('add_effect',track=self.id,device='hall')
        lib.save(self.doc)
        self.before=lib.dump(self.doc)
        target=dict(track=self.id,slot=0,device='hall')
        self.locks=[dict(self.g,kind='gear',gear=dict(slot=0,device='hall',param='decay',master=False))]
        out=self.mutate('set_device_param',**target,param='decay',value=3)
        self.assertAlmostEqual(out['tracks'][0]['fx'][0]['params']['decay'],3)
        self.deny('set_device_param',**target,param='mix',value=40)
        self.deny('set_device_param',**target,param='decay',value=200)
        self.deny('remove_effect',**target)
        self.locks=[]
        self.mutate('remove_effect',**target)
        self.deny('remove_effect',**dict(target,device='delay'))
        for bad in (True, -1, 25):
            self.deny('remove_effect',**dict(target,slot=bad))

    def test_control_and_new_song_do_not_smuggle_commands(self):
        p=self.mutate('new_project',title='new',bpm=155,meter=[6,8])
        self.assertFalse(lib.current(p['id']).exists())
        self.assertNotEqual(self.doc['id'],p['id'])
        self.assertEqual(self.mutate('set_tempo',beat=2,bpm=142)['tempo'],[[0,120],[2,142]])
        self.assertEqual(self.mutate('set_markers',markers=[dict(beat=0,name='A')])['markers'],[[0,'A']])
        for name in ('save','run','load','register','export','backup','mcp-original','discard','import','new'):
            self.deny(name)
        self.deny('new_project',title='new',id='existing')
        self.deny('add_track',name='T',instrument='unregistered')
        self.deny('set_track',track=self.id,pan=True)
        self.deny('set_track',track=self.id,name='A\nB')
        self.deny('set_tempo',meter=[4,3])
        self.deny('set_markers',markers=[dict(beat=1,name='B'),dict(beat=0,name='A')])
        self.deny('stop',command='save')
        self.deny('play',**{'from':2,'to':1})
        self.assertIn('data',self.call('stop'))
        self.assertIn('data',self.call('play',**{'from':0,'to':1}))
        self.assertIn('data',self.call('point_at',track=self.id,start=0,end=1,text='Here',pitch=60))

    def test_external_plugins_cannot_be_started(self):
        db={'dev_external':dict(name='X',kind='instrument',format='clap',params=[]),
            'dev_fx':dict(name='Y',kind='fx',format='vst3',params=[])}
        with patch.object(m.equipment,'devices',return_value=db):
            self.deny('set_track',track=self.id,instrument='dev_external')
            self.deny('add_effect',track=self.id,device='dev_fx')
            self.t['voice']='dev_external'
            self.assertIn('refused',self.call('play',**{'from':0,'to':1}))
            self.assertIn('refused',self.call('set_device_param',track=self.id,device='dev_external',slot=-1,param='x',value=1))
