"""Cross-layer tests. Synthetic material only, no provider or device required."""
from pathlib import Path
import copy
import unittest
import sys

sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
import library as lib
import engine
import numpy as np
from desktop import arranger as ar, guided, timbres

def example(style='symphony',seconds=0,**kwargs):
    voices=ar.choices(style)
    sections=[]
    for j in range(8 if seconds>=150 else 4 if seconds else 2):
        sections.append(dict(scene=['chorus','verse','build','solo','break','verse','chorus','final'][j],
            melody=f'1-3{j+1}|6-51|2-36|5---',answer='0-35|6000|3-21|1000',roots='1645',energy=str(j%4+2)))
    p=dict(title='Test',story='Testing',bpm=148,meter='4/4',tonic='D',mode='minor',lead=voices[0],
        reply=voices[-1],ending='strong',style=style,sections=sections,
        order='ABCDEFGH'[:len(sections)],players='default' if style!='custom' else 'run:ep drum:timp')
    p.update(kwargs)
    return p

def args(p,seconds=0):
    return dict(doc=lib.create('Test',p['bpm'],list(map(int,p['meter'].split('/')))),plan=p,approved=True,seconds=seconds)

class ArrangerTest(unittest.TestCase):
    def test_prompts(self):
        for text,key in [('SUPER EUROBEAT','euro'),('テクノ','techno'),('K-POP','kpop'),('J－POP','jpop'),
                         ('デスメタル','death'),('EDM','festival'),('トラディショナル','folk'),
                         ('ハードロック','hardrock'),('ゴシックメタル','gothic'),('和楽器','japan'),('演歌','enka'),
                         ('オーケストラ','symphony'),('ピアノだけ','solo'),('自由に','auto')]:
            self.assertEqual(ar.identify(text),key)
        self.assertEqual(ar.identify('演歌じゃなくてEDM'),'festival')

    def test_each_arrangement_prints_audio_and_midi(self):
        for name in ar.PROFILES:
            with self.subTest(name=name):
                q=args(example(name))
                original=copy.deepcopy(q)
                result=guided.generate(q)
                self.assertEqual(original,q)
                doc=result['doc']
                self.assertEqual(len(doc['tracks']),len(ar.check(q['plan'],0)))
                self.assertEqual(len(lib.decode_midi(lib.export_midi(doc)).tracks),1+len(doc['tracks']))
                with engine.Mixer(doc) as mix:
                    y,_=mix.render(0,4096)
                    self.assertTrue(np.isfinite(y).all())
                    self.assertGreater(abs(y).max(),.001)
                for t in doc['tracks']:
                    self.assertTrue(t['notes'])
                    self.assertEqual(t['notes'],sorted(t['notes']))
                    for b,d,n,v,ch in t['notes']:
                        self.assertLessEqual(b+d,result['length']+.00001)
                        self.assertEqual(ch==9,t['drum'])
                if name in ('death','euro','techno','festival','hardrock','kpop'):
                    self.assertFalse({'horn','vln','vshort','flute','bass'} & {t['voice'] for t in doc['tracks']})
                if name=='symphony':
                    self.assertGreaterEqual(len(doc['tracks']),16)
                if name=='solo':self.assertEqual(len(doc['tracks']),2)

    def test_opening_break_preview_matches_render(self):
        for style in ar.PROFILES:
            with self.subTest(style=style):
                p=example(style)
                p['sections'][0]['scene']='break'
                original=copy.deepcopy(p)
                preview=ar.preview(p,style=style)
                roles=[s['role'] for s in preview['seats']]
                self.assertEqual(roles,list(ar.check(p,0)))
                self.assertNotIn('fill',roles)
                for density in (-1,0,1):
                    tracks=guided.generate(dict(args(p),density=density))['doc']['tracks']
                    self.assertEqual(len(tracks),preview['trackCount'])
                    self.assertEqual([t['name'].split('　')[0] for t in tracks],
                                     [ar.NAMES[r] for r in roles])
                    self.assertTrue(all(t['notes'] for t in tracks))
                self.assertEqual(p,original)

    def test_rests_and_truncated_order(self):
        p=example('symphony',order='AAB')
        p['sections'][0].update(scene='break',answer='0|0|0|0',groove='kick:x...x...')
        roles=ar.check(p,0)
        self.assertIn('kick',roles)
        self.assertNotIn('reply',roles)
        self.assertNotIn('fill',roles)
        doc=guided.generate(dict(args(p),sources={'theme':'flute'}))['doc']
        self.assertEqual(doc['tracks'][0]['voice'],'flute')
        self.assertEqual(len(doc['tracks']),len(roles))
        p['sections'][0]['melody']='0|0|0|0'
        with self.assertRaisesRegex(ValueError,'主旋律'):ar.check(p,0)
        p=example('symphony')
        self.assertIn('fill',ar.check(p,0))
        self.assertTrue(any(t['name'].startswith('フィル') and t['notes']
                            for t in guided.generate(args(p))['doc']['tracks']))

    def test_instruments_distinct_and_seekable(self):
        fingerprints=set()
        for v in timbres.LABELS:
            pitch=36 if v in timbres.KITS else 60
            y=engine.pitched(v,pitch,.3,0,15000,vel=90,take=3)
            self.assertTrue(np.isfinite(y).all())
            self.assertGreater(np.max(abs(y)),.03)
            self.assertLess(np.max(abs(y)),4)
            z=engine.pitched(v,pitch,.3,8307,2371,vel=90,take=3)
            np.testing.assert_allclose(z,y[8307:10678],atol=1e-6)
            fingerprints.add(y.tobytes())
        self.assertEqual(len(fingerprints),len(timbres.PATCHES))
        for v in timbres.KITS:
            pads=(36,38,42,46,41,43,45,48,37,39,44,49,50,51,54,56)
            self.assertEqual(len({engine.pitched(v,n,.1,0,4000).tobytes() for n in pads}),16)

    def test_custom_voices_and_rejections(self):
        for bad in [dict(players='bass:undefined'),dict(lead='vln'),dict(players='kick:pno'),
                    dict(players='kick:clubkit'),dict(order='AAAA'),dict(bpm=True)]:
            with self.assertRaises(ValueError):ar.check(example('death',**bad),0)
        s=example('custom',players='bass:acid run:koto kick:clubkit')
        self.assertEqual(len(guided.generate(args(s))['doc']['tracks']),5)
        s['sections'][1]['melody']=s['sections'][0]['melody']
        with self.assertRaises(ValueError):ar.check(s,0)
        with self.assertRaises(ValueError):ar.preview(example('symphony'),style='festival')

    def test_full_length_not_locked_to_four_four(self):
        for meter in ['4/4','6/8','3/4','12/8']:
            p=example('symphony',150,meter=meter)
            x=args(p,150)
            full=guided.generate(x)
            self.assertAlmostEqual(full['length']*60/p['bpm'],150,delta=5)
            soft=guided.generate(dict(x,density=-1))
            hard=guided.generate(dict(x,density=1))
            line=lambda r:[n[:3] for n in r['doc']['tracks'][0]['notes']]
            self.assertEqual(line(soft),line(hard))
            self.assertGreater(hard['notes'],soft['notes'])

    def test_agent_rhythm_overrides(self):
        p=example('death')
        p['sections'][0]['groove']='kick:x..x.xx. bass:x...x.x. chug:.x..x..x'
        t=guided.generate(args(p))['doc']['tracks']
        first=lambda part:[n[0] for n in part['notes'] if n[0]<4]
        self.assertEqual(first(next(x for x in t if x['name'].startswith('キック'))),[0,1.5,2.5,3])
        self.assertEqual(first(next(x for x in t if x['name'].startswith('ベース'))),[0,2,3])
        for mask in ('kick:x','kick:xxxxxxxx kick:xxxxxxxx','reply:xxxxxxxx','snare:........'):
            p['sections'][0]['groove']=mask
            with self.assertRaises(ValueError):ar.check(p,0)

    def test_no_drums_from_string_fallback(self):
        pats={}
        for k in ('festival','kpop','techno','death','hardrock','euro','folk'):
            t=guided.generate(args(example(k)))['doc']['tracks']
            pats[k]=tuple(tuple(n[0] for n in part['notes']) for part in t if part['drum'])
        self.assertEqual(len(set(pats.values())),len(pats))

if __name__=='__main__':unittest.main()
