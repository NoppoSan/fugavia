"""Read-only fixtures for the native inspector. No song or external agent required."""
import copy,sys,unittest
from pathlib import Path
sys.path.insert(0,str(Path(__file__).resolve().parents[1]))
from desktop import actions,techniques

def voice(keys,name="one",step=1,at=0,gate=.8):
    return dict(id=name,name=name,channel=0,notes=[[at+i*step,gate*step,k,92,0] for i,k in enumerate(keys)])
def score(*tracks,meter=(4,4)):
    return dict(meter=list(meter),tracks=list(tracks))
def kinds(*tracks,meter=(4,4)):
    return {h['type'] for h in actions.detect(score(*tracks,meter=meter))}
def chord(blocks):
    t=voice([])
    t['notes']=[[i,.95,p,90,0] for i,b in enumerate(blocks) for p in b]
    return t

class Techniques(unittest.TestCase):
    def test_sequences_and_context(self):
        for amount,kind in [(2,'A'),(-2,'D')]:
            t=voice([60+j*amount+x for j in range(3) for x in (0,4,2,1)])
            h=next(h for h in actions.detect(score(t),t) if h['type']==kind)
            self.assertEqual(h['steps'],[amount,amount])
            self.assertEqual((h['at'],h['until']),(0,12))
        self.assertIn('SEQ_UP',kinds(voice([60,64,62,62,66,64,64,68,66],step=.5)))
        self.assertIn('SEQ_DN',kinds(voice([60,64,62,58,62,60,56,60,58],step=.5)))
    def test_diatonic_sequence(self):
        for notes,kind in [([60,64,62,62,65,64,64,67,65],'SEQ_UP'),
                           ([64,67,65,62,65,64,60,64,62],'SEQ_DN')]:
            t=voice(notes,step=.5)
            hit=next(h for h in actions.detect(score(t),t) if h['type']==kind)
            self.assertTrue(hit['candidate'])
            self.assertIn('全音階',hit['desc'])
            t['notes'][-1][2]+=3
            self.assertNotIn(kind,kinds(t))
    def test_transformations(self):
        for answer,code in [([66,64,61,65],'INV'),([61,65,62,60],'RET'),([67,63,66,68],'RI'),([60,62,65,61],'REP')]:
            with self.subTest(code=code):
                t=voice([60,62,65,61]+answer)
                self.assertIn(code,kinds(t))
                t['notes'][-2][0]+=.17
                self.assertNotIn(code,kinds(t))
    def test_augmentation_and_diminution(self):
        for step,code in [(2,'AUG'),(.5,'DIM')]:
            t=voice([60,62,65,61])
            t['notes']+=voice([60,62,65,61],step=step,at=4)['notes']
            self.assertIn(code,kinds(t))
            t['notes'][-1][1]=.1
            self.assertNotIn(code,kinds(t))
    def test_rep_and_ostinato(self):
        self.assertIn('OST',kinds(voice([60,67,62,63]*3)))
        self.assertNotIn('OST',kinds(voice([60,67,62,63]*2)))
        self.assertFalse(kinds(voice([60,60])))
    def test_scale_and_arpeggio(self):
        for v,k in [([65,64,63,62,61],'CHR'),([60,62,64,65,67],'STEP'),([60,64,67,72],'ARP')]:
            self.assertIn(k,kinds(voice(v)))
        self.assertNotIn('ARP',kinds(voice([60,64,68,69])))
        self.assertNotIn('ARP',kinds(chord([[60,64,67],[60,64,67]])))
    def test_ornament(self):
        self.assertIn('TRILL',kinds(voice([60,62]*4,step=.125)))
        self.assertIn('TREMOLO',kinds(voice([60]*8,step=.25)))
        self.assertNotIn('TRILL',kinds(voice([60,62]*4,step=.5)))
    def test_syncopation(self):
        short=voice([55,55,55],at=.5,gate=.2)
        self.assertIn('OFF',kinds(short))
        self.assertNotIn('SYN',kinds(short))
        self.assertIn('SYN',kinds(voice([55],at=.5)))
        self.assertNotIn('SYN',kinds(voice([55],at=.5,gate=.5)))
        self.assertIn('OFF',kinds(voice([57,59,60],step=1.5,at=.75),meter=(6,8)))
    def test_shared_motif_and_bass(self):
        line=[60,62,64,65]*2
        self.assertNotIn('IMIT',kinds(voice(line),voice(line,'two')))
        self.assertNotIn('PED',kinds(voice([53],gate=8),voice([60,62,64],'high'),voice([36,38,40],'bass')))
        self.assertIn('OFF',kinds(voice([60]*3,step=1.5,at=.5),meter=(6,8)))

    def test_voice_pairs(self):
        a=voice([60,62,64,65,67])
        for delta,kind in [(3,'PAR3'),(9,'PAR6'),(12,'OCT')]:
            b=voice([60+delta,62+delta,64+delta,65+delta,67+delta],'two')
            self.assertIn(kind,kinds(a,b))
            self.assertNotIn(kind,kinds(a))
        self.assertIn('CON',kinds(a,voice([72,70,69,66,65],'two')))
        self.assertIn('IMIT',kinds(a,voice([67,69,71,72,74],'two',at=2)))
        self.assertNotIn('IMIT',kinds(a,voice([67,69,71,72,74],'two')))
    def test_unmatched_attacks_not_parallel(self):
        a=voice([60,62,64,65]);b=voice([72,74,76,77],'two')
        a['notes'].append([1.5,.35,60,92,0])
        self.assertNotIn('OCT',kinds(a,b))
        self.assertNotIn('OCT',kinds(b,a))
    def test_pedal(self):
        low=voice([36],gate=8)
        self.assertNotIn('PED',kinds(low))
        self.assertIn('PED',kinds(low,voice([60,64,62,67,60],'high')))
    def test_harmony(self):
        ii=[50,53,57,60];V7=[55,59,62,65];I=[48,52,55]
        self.assertIn('DOM',kinds(chord([V7,I])))
        self.assertIn('TWO',kinds(chord([ii,V7,I])))
        self.assertIn('SUS',kinds(chord([[48,53,55],I])))
        self.assertNotIn('DOM',kinds(chord([[55,59,62],I])))
        self.assertNotIn('TWO',kinds(chord([ii,V7,[50,54,57]])))
    def test_drums_and_empty_excluded(self):
        t=voice([60,62]*6,step=.125)
        t['drum']=True;self.assertFalse(kinds(t))
        t['drum']=False
        for n in t['notes']:n[4]=9
        self.assertFalse(kinds(t))
        self.assertFalse(kinds(voice([])))
    def test_bounds_paging_and_no_mutation(self):
        a=voice([60]*135,at=.5)
        q=dict(doc=score(a),track='one',all=False,a=1.3,b=1.5)
        original=copy.deepcopy(q)
        self.assertNotIn('SYN',[h['type'] for h in actions.analysis(q)['hits']])
        self.assertEqual(actions.catalogue(dict(q,group='リズム',filter='シンコ',offset=120))['total'],135)
        self.assertEqual(len(actions.catalogue(dict(q,group='リズム',filter='シンコ',offset=120))['items']),15)
        self.assertEqual(q,original)
        self.assertFalse(actions.analysis(dict(q,b=q['a']))['hits'])
        a['notes']=[]
        self.assertFalse(actions.catalogue(q)['items'])
    def test_scope_and_clipping(self):
        a=voice([60,62,64,65])
        b=voice([72,74,76,77],'two')
        q=dict(doc=score(a,b),track='one',a=.5,b=3)
        self.assertNotIn('OCT',[h['type'] for h in actions.analysis(q)['hits']])
        info=actions.analysis(dict(q,all=True))
        self.assertIn('OCT',[h['type'] for h in info['hits']])
        self.assertEqual((info['count'],info['sentCount']),(3,2))
if __name__=='__main__':unittest.main(verbosity=2)
