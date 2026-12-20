"""Selection analysis and declarative editing shared by the desktop controls and MCP operations."""
from library import *
import equipment,unicodedata
from collections import defaultdict, Counter
from engine import VOICES
from desktop import techniques
def barlen(p):
    a,b=p['meter'];return a*4/b
def focus(p,q):
    return next((t for t in p['tracks'] if t['id']==q.get('track')),None)
def bounded(v,lo,hi):return max(lo,min(hi,v))
def subset(t,a,b,overlap=False):
    return sorted([n for n in t['notes'] if (n[0]+n[1]>a if overlap else n[0]>=a) and n[0]<b],key=lambda n:(n[0],n[2]))
def _sequences(p,t=None):
    bar=barlen(p);chroma=defaultdict(lambda:[0.]*12);out=[]
    for row in ([t] if t else p['tracks']):
        if row.get('drum') or row.get('channel')==9:continue
        starts=defaultdict(list)
        for b,d,k,v,ch in row['notes']:
            if ch==9:continue
            i=int((b+1e-8)//bar)
            starts[i].append((b-i*bar,k))
            for j in range(i,min(i+1000,int((b+d-1e-8)//bar))+1):
                chroma[j][int(k)%12]+=max(0,min((j+1)*bar,b+d)-max(j*bar,b))
        for ns in starts.values():ns.sort()
        def diff(i):
            a=starts.get(i,[]);b=starts.get(i+1,[])
            if len(a)<3 or len(a)!=len(b):return 0
            n=b[0][1]-a[0][1]
            return n if 0<abs(n)<=5 and all(abs(x[0]-y[0])<=bar/32+1e-7 and y[1]-x[1]==n for x,y in zip(a,b)) else 0
        last=-1
        for i in sorted(starts):
            if i<last:continue
            d=diff(i)
            if not d:continue
            steps=[];j=i
            while d*diff(j)>0:steps.append(diff(j));j+=1
            if len(steps)>1:
                last=j+1
                out.append(dict(start=i,end=j,type='A' if d>0 else 'D',steps=steps,track=row['id'],who=row['name'],title='上行ゼクエンツ' if d>0 else '下行ゼクエンツ',desc='同じ音程の形とリズムが、移調しながら続いています。'))
    shifts={}
    for i,a in chroma.items():
        b=chroma.get(i+1)
        if not b or min(sum(a),sum(b))<bar*.5:continue
        vals=[sum(a[j]*b[(j+k)%12] for j in range(12))for k in range(12)]
        k=vals.index(max(vals))
        if k in (1,2) and vals[k]>vals[0]*1.15:shifts[i]=k
    for i in sorted(shifts):
        if i-1 in shifts:continue
        j=i;steps=[]
        while j in shifts:steps.append(shifts[j]);j+=1
        if len(steps)>=2:out.append(dict(start=i,end=j,type='B',steps=steps,track=t['id'] if t else '',who=t['name'] if t else '全トラック',title='段階上昇' if t else '合奏の段階上昇',desc='隣り合う小節で音名の分布が1〜2半音ずつ上昇しています。主旋律の移調とは分けて判断します。'))
    return sorted(out,key=lambda z:(z['start'],z['type']))
_recent=[]
def detect(p,t=None):
    """Cache only exact note data in memory. Never persist analysis into the project."""
    tracks=[t] if t is not None else p['tracks']
    key=dump([p['meter'],[[r['id'],r['name'],r.get('channel'),r.get('drum'),r['notes']] for r in tracks]])
    for data,results in _recent[:]:
        if data==key:return results
    bar=barlen(p)
    basics=_sequences(p,t)
    for h in basics:
        h.update(group='傾向' if h['type']=='B' else '動機',candidate=h['type']=='B',
                 at=h['start']*bar,until=(h['end']+1)*bar,points=[],ids=[h['track']] if h.get('track') else [])
        if h['type']!='B':h['desc']='同形の音列と発音位置。小節ごとの移調幅 '+', '.join(f'{v:+d}' for v in h['steps'][:8])+' 半音'
    known={(h['track'],h['start'],h['type']) for h in basics if h['type']!='B'}
    for h in techniques.analyze(tracks,p['meter']):
        if h['type'] in ('SEQ_UP','SEQ_DN') and (h['track'],h['start'],'A' if h['type']=='SEQ_UP' else 'D') in known:continue
        basics.append(h)
    basics.sort(key=lambda h:(h['at'],h['candidate'],h['type']))
    _recent.insert(0,(key,basics))
    del _recent[3:]
    return basics

def priority(h,t,a,b):
    rank={'A':0,'D':0,'SEQ_UP':0,'SEQ_DN':0,'INV':1,'RET':1,'RI':1,'AUG':1,'DIM':1,'IMIT':2,
          'OST':3,'PED':3,'CON':4,'PAR3':4,'PAR6':4,'OCT':4,'B':5,'REP':6,'SYN':10}.get(h['type'],7)
    primary=t and t['id'] in h['ids']
    return (0 if h['type'] in ('A','D') and primary else 1 if h['type']=='B' and not h['ids'] else 2 if primary else 3,rank,abs(h['at']-a))

def in_range(h,a,b):
    return b>a and h['at']<b-1e-7 and h['until']>a+1e-7

def analysis(q):
    p=q['doc'];t=focus(p,q);a=q['a'];b=q['b']
    all_hits=detect(p,None if q.get('all') else t)
    hits=sorted([h for h in all_hits if in_range(h,a,b)],key=lambda h:priority(h,t,a,b))
    ns=subset(t,a,b,True) if t and b>a else []
    line=[];last=None
    for n in ns:
        if last is None or n[0]-last>.02:line.append(n[2]);last=n[0]
        else:line[-1]=max(line[-1],n[2])
    title='範囲を選んで解析';desc='目盛りや波形をドラッグして区間を指定します。'
    if b>a:
        title='一致する音型なし' if ns else 'MIDI 音符なし'
        desc='範囲を広げるか、合奏の解析を試してください。' if ns else '録音はピアノロールで音高を推定すると解析できます。'
        if t and (t.get('drum') or t.get('channel')==9):
            title,desc='打楽器パート','音高を使う判定から打楽器を除外しています。'
    # Entire selection is ranked before limiting the UI result. The catalogue is paged.
    return dict(hits=hits[:120],hitCount=len(hits),patterns=all_hits[:60],total=len(all_hits),
                title=title,desc=desc,line=line[:40],keys=sorted(set(n[2] for n in ns)),count=len(ns),
                sentCount=sum(1 for n in ns if n[0]>=a))

def catalogue(q):
    p=q['doc'];t=focus(p,q)
    data=detect(p,None if q.get('all') else t)
    if q.get('here'):
        data=sorted((h for h in data if in_range(h,q['a'],q['b'])),key=lambda h:priority(h,t,q['a'],q['b']))
    if q.get('group'):data=[h for h in data if h['group']==q['group']]
    match=unicodedata.normalize('NFKC',q.get('filter','')).lower().strip()
    if match:data=[h for h in data if match in unicodedata.normalize('NFKC',h['group']+' '+h['title']+' '+h['who']).lower()]
    offset=max(0,int(q.get('offset',0)))
    return dict(total=len(data),items=data[offset:offset+40])

def voices():
    return {**VOICES,**{k:v['name']for k,v in equipment.devices().items() if v['kind']=='instrument'}}
def zone(t,a,b):
    if not t['clips'] or t['mode']=='midi':return
    t['mode']='linked';zones=[]
    for l,r in sorted([*t.get('zones',[]),[max(0,a-.025),b+.08]]):
        if zones and l<=zones[-1][1]+.08:zones[-1][1]=max(r,zones[-1][1])
        else:zones.append([l,r])
    t['zones']=zones
def needs_guitar_amp(t, key):
    return (key=='live_gtr' and t['voice']!=key and
            not any(f['device']=='power_amp' for f in t.get('fx',())))


def voice(t,key):
    must(key in voices(),'未登録の音源です')
    must(t['notes'] or not t['clips'],'先にMIDI音符を作成してください')
    if t['voice']!=key:
        if needs_guitar_amp(t,key):
            must(len(t.get('fx',()))<24,'アンプを追加するためにFXを1台外してください。')
            t.setdefault('fx',[]).insert(0,dict(device='power_amp',params={},bypass=False))
        t['voiceParams']={}
    from desktop.timbres import KITS
    t.update(voice=key,overrideVoice=True,mode='midi',drum=key=='kit' or key in KITS or bool(equipment.devices().get(key,{}).get('drum')))
    if t['drum'] or t.get('channel')==9:
        t['channel']=9 if t['drum'] else 0
        for n in t['notes']:n[4]=t['channel']
def controls(p,t,a,b,changes):
    db=equipment.devices();labels=[]
    for c in changes:
        master=c['target']=='master';row=p if master else t
        op=c['action'];key=c['device'];v=c['value'];i=c['slot']
        units=row.setdefault('fx',[]);d=db.get(key)
        if op in ('remove','set','bypass'):
            must(0<=i<len(units) and units[i]['device']==key and d,'FXの指定が一致しません')
        if op=='voice':must(not master);voice(t,key);label='音源　'+voices()[key]
        elif op=='insert':
            must(d and d['kind']=='fx' and len(units)<24,'FXを追加できません')
            params={}
            if key=='section_bus':
                assigned={round(f.get('params',{}).get('group',1)) for f in units if f['device']==key}
                params['group']=next(i for i in range(1,13) if i not in assigned)
            units.append(dict(device=key,params=params,bypass=False,range=[a,b] if c['range'] else None))
            label=d['name']+' 追加'+('（選択範囲）' if c['range'] else '（全体）')
        elif op=='bypass':units[i]['bypass']=bool(v);label=d['name']+(' OFF' if v else ' ON')
        elif op=='remove':units.pop(i);label=d['name']+' 解除'
        elif op in ('set','tone'):
            if op=='tone':must(not master and key==t['voice'] and d)
            param=c['param'];equipment.check_params(d,{param:v})
            meta=next(x for x in d['params'] if x['id']==param)
            if meta['step']>0:v=bounded(meta['min']+round((v-meta['min'])/meta['step'])*meta['step'],meta['min'],meta['max'])
            params=t.setdefault('voiceParams',{}) if op=='tone' else units[i].setdefault('params',{})
            params[param]=v;label=d['name']+'　'+meta['name']+' '+str(round(v,4))+meta.get('unit','')
        elif op=='level':must(-48<=v<=6);row['master' if master else 'vol']=v;label='音量 '+str(v)+' dB'
        elif op=='pan':must(not master and -1<=v<=1);t['pan']=v;label='パン '+str(round(v*100))
        else:raise ValueError('未対応の操作')
        labels.append(('マスター' if master else 'トラック')+'　'+label)
    return labels
