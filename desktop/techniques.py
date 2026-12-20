"""Deterministic MIDI evidence. Times in quarter-note beats, spans half-open.
Do not infer composer intent or assign a harmonic function from a single note.
"""
from collections import defaultdict
import math

NAMES = {
    'A':('動機','上行ゼクエンツ'), 'D':('動機','下行ゼクエンツ'),
    'B':('傾向','段階上昇'), 'SEQ_UP':('動機','上行ゼクエンツ'),
    'SEQ_DN':('動機','下行ゼクエンツ'), 'OST':('動機','オスティナート'),
    'REP':('動機','動機の反復'), 'INV':('動機','反行形'),
    'RET':('動機','逆行形'), 'RI':('動機','逆行反行形'),
    'AUG':('動機','リズムの拡大'), 'DIM':('動機','リズムの縮小'),
    'CHR':('旋律','半音階進行'), 'STEP':('旋律','順次進行'),
    'ARP':('旋律','分散和音'), 'TRILL':('装飾','トリル'),
    'TREMOLO':('装飾','同音トレモロ'), 'SYN':('リズム','シンコペーション'),
    'OFF':('リズム','裏拍の反復'), 'PED':('声部','保続音'),
    'PAR3':('声部','3度の並行進行'), 'PAR6':('声部','6度の並行進行'),
    'OCT':('声部','オクターブの重複'), 'CON':('声部','反進行'),
    'IMIT':('声部','模倣'), 'DOM':('和声','属七の解決'),
    'TWO':('和声','ツーファイブワン'), 'SUS':('和声','sus4 の解決'),
}
EPS=.03
def intervals(xs):
    return [b-a for a,b in zip(xs,xs[1:])]

def stream(t):
    # One event per attack. A vertical chord isn't a one-voice melody.
    notes=sorted((float(b),int(k),float(d)) for b,d,k,v,c in t['notes'] if c!=9)
    out=[]
    for b,k,d in notes:
        if out and abs(b-out[-1][0])<.012:
            if k>out[-1][1]:out[-1]=(out[-1][0],k,d,True)
            else:out[-1]=(*out[-1][:3],True)
        else:out.append((b,k,d,False))
    return out

def _line(ns,bar):
    seq=[]
    for e in ns:
        if e[3] or (seq and (e[0]-seq[-1][0]>bar or seq[-1][0]+seq[-1][2]>e[0]+max(.08,.20*seq[-1][2]))):
            if len(seq)>1:yield seq
            seq=[]
        if not e[3]:seq.append(e)
    if len(seq)>1:yield seq

def match(a,b,k=1,reverse=False):
    if reverse:
        # Reverse the gaps, including the articulated lengths, independently.
        a=a[::-1]
    return (all(abs(x[2]*k-y[2])<=max(.045,.15*y[2]) for x,y in zip(a,b)) and
            all(abs(abs(a[i][0]-a[i-1][0])*k-(b[i][0]-b[i-1][0]))<=EPS for i in range(1,len(a))))

# Keep diatonic answers separate from exact transposition. Require a single
# seven-note collection, constant scale-degree shift and three even statements.
DIATONIC=(0,2,4,5,7,9,11)
def tonal(ns,pitch,i,size):
    end=i+size*3
    if end>len(ns):return None
    a=ns[i:i+size];b=ns[i+size:i+2*size];c=ns[i+2*size:end]
    d=b[0][1]-a[0][1];e=c[0][1]-b[0][1]
    if d*e<=0 or max(abs(d),abs(e))>7 or abs(d-e)>1:return None
    if abs(b[0][0]*2-a[0][0]-c[0][0])>EPS or not match(a,b) or not match(b,c):return None
    notes=pitch[i:end]
    if not 5<=len({x%12 for x in notes})<=7:return None
    for root in range(12):
        if not all((x-root)%12 in DIATONIC for x in notes):continue
        degrees=[7*((x-root)//12)+DIATONIC.index((x-root)%12) for x in notes]
        shifts={y-x for x,y in zip(degrees,degrees[size:])}
        if len(shifts)==1 and 1<=abs(next(iter(shifts)))<=4:
            return ('SEQ_UP' if d>0 else 'SEQ_DN',f'全音階上で{size}音の形を3回反復。開始音の移動 {d:+d}, {e:+d} 半音。調は未確定')
    return None

def motif(ns,put):
    n=len(ns)
    if n<6:return
    pitch=[z[1] for z in ns]
    occupied=-1
    for i in range(n-5):
        if i<occupied:continue
        best=None
        for size in range(3,min(8,(n-i)//2)+1):
            j=i+size
            p=pitch[i:j];q=pitch[j:j+size]
            if len(set(p))<3:continue
            d=intervals(p);e=intervals(q)
            if len(set(d))==1:continue
            a=ns[i:j];b=ns[j:j+size]
            kind='';length=2*size;candidate=False
            if d==e:
                if match(a,b,2):kind='AUG';detail='後半の音価と発音間隔が約2倍'
                elif match(a,b,.5):kind='DIM';detail='後半の音価と発音間隔が約1/2'
                elif match(a,b):
                    shift=q[0]-p[0];shifts=[];r=j
                    while r+size<=n:
                        delta=pitch[r]-pitch[r-size]
                        if (shift==0 and delta!=0) or (shift!=0 and (delta*shift<=0 or abs(delta)>7)):break
                        if intervals(pitch[r:r+size])!=d or not match(a,ns[r:r+size]):break
                        if shifts and abs(ns[r][0]-ns[r-size][0]-(ns[j][0]-ns[i][0]))>EPS:break
                        shifts.append(delta);r+=size
                    if not shift and shifts:
                        kind='OST' if len(shifts)>=2 else 'REP'
                        detail=f'{size}音の音型とリズムが{len(shifts)+1}回一致'
                    elif len(shifts)>=2:
                        kind='SEQ_UP' if shift>0 else 'SEQ_DN'
                        detail=f'{size}音の音型が{len(shifts)+1}回。移調幅 '+', '.join(f'{x:+d}' for x in shifts[:6])+' 半音'
                    length=r-i
            elif size>=4 and d==[-v for v in e] and match(a,b):
                kind='INV';detail='対応する音程の大きさを保ち、方向を反転'
            elif size>=4 and e==[-v for v in d[::-1]] and match(a,b,reverse=True):
                kind='RET';detail='後半は前半の音高と音価を逆の順で再現（移調を許容）'
            elif size>=4 and e==d[::-1] and match(a,b,reverse=True):
                kind='RI';detail='逆の順に並べた音列の上下を反転'
            if not kind:
                inferred=tonal(ns,pitch,i,size)
                if inferred:
                    kind,detail=inferred
                    candidate=True
                    length=3*size
            if kind:
                if kind in ('INV','RET','RI','AUG','DIM'):
                    detail+='。音程列 '+','.join(f'{v:+d}' for v in d)+' → '+','.join(f'{v:+d}' for v in e)+' 半音'
                    candidate=True
                # Prefer the shortest true period of a repeating figure.
                if best is None or length>best[0]:best=(length,kind,detail,candidate)
        if best:
            length,kind,detail,candidate=best
            put(kind,ns[i:i+length],detail,candidate)
            occupied=i+length-1

def melodic(ns,put):
    n=len(ns)
    if n<3:return
    pitch=[z[1] for z in ns]
    d=intervals(pitch)
    i=0
    while i<len(d):
        if abs(d[i]) not in (1,2):i+=1;continue
        j=i+1
        while j<len(d) and d[j]*d[i]>0 and abs(d[j]) in (1,2):j+=1
        if j-i>=3:
            chromatic=all(abs(v)==1 for v in d[i:j])
            if chromatic or j-i>=4:
                put('CHR' if chromatic else 'STEP',ns[i:j+1],
                    f'{j-i+1}音が'+('半音ずつ' if chromatic else '半音・全音で')+('上行' if d[i]>0 else '下行'))
        i=j
    i=0
    while i<n-3:
        delta=ns[i+1][0]-ns[i][0]
        if delta<=.26 and abs(d[i])<=2:
            j=i+2
            while j<n and pitch[j]==pitch[j-2] and abs(ns[j][0]-ns[j-1][0]-delta)<.024:j+=1
            if j-i>=6:
                put('TRILL' if d[i] else 'TREMOLO',ns[i:j],f'{j-i}音の'+('隣接音交替' if d[i] else '同音連打')+f'。間隔 {delta:.3g} 拍',True)
                i=j;continue
        i+=1
    i=0
    chords={(0,4,7):'長三和音',(0,3,7):'短三和音',(0,3,6):'減三和音',(0,4,8):'増三和音'}
    while i<=n-4:
        pc={v%12 for v in pitch[i:i+4]}
        if len(pc)==3 and min(abs(x) for x in d[i:i+3])>=3:
            label=next((chords[z] for root in sorted(pc) if (z:=tuple(sorted((k-root)%12 for k in pc))) in chords),None)
            if label:
                j=i+4
                while j<n and pitch[j]%12 in pc and abs(d[j-1])>=3:j+=1
                put('ARP',ns[i:j],f'{label}の構成音を順に発音。{j-i}音',True)
                i=j;continue
        i+=1

def rhythm(ns,unit,put):
    # Test the actual metric boundary. Short upbeats alone aren't syncopation.
    run=[]
    for k,x in enumerate(ns):
        at,p,d,_=x
        beat=at/unit
        divisions=(1/3,.5,2/3) if unit==1.5 else (.5,)
        half=any(abs(beat-int(beat)-d)*unit<=EPS for d in divisions)
        if half and at+d>(math.floor(beat)+1)*unit+EPS and (k+1==len(ns) or ns[k+1][0]>(math.floor(beat)+1)*unit+EPS):
            put('SYN',[x],'裏拍で発音し、次の拍頭を越えて持続',True)
        if run and (not half or abs(at-run[-1][0]-unit)>EPS):
            if len(run)>=3:put('OFF',run,f'裏拍からの発音が{len(run)}回連続')
            run=[]
        if half:run.append(x)
    if len(run)>=3:put('OFF',run,f'裏拍からの発音が{len(run)}回連続')

def parts(rows,bar,unit,report):
    # Only compare synchronous voices. Keep the strongest evidence for doubled desks.
    starts=defaultdict(list);sustains=[]
    for t,ns in rows:
        for x in ns:
            if not x[3]:starts[round(x[0]*24)].append((t,x))
            if x[2]>=bar*1.8:sustains.append((t,x))
    seen=set()
    import bisect
    low=defaultdict(list)
    for _,notes in rows:
        for pos,key,duration,_ in notes:low[key].append((pos,pos+duration))
    ends={}
    for key,notes in low.items():
        latest=[]
        for pos,end in sorted(notes):
            latest.append((pos,max(end,latest[-1][1] if latest else 0)))
        ends[key]=latest
    for t,x in sustains:
        if any(key<x[1] and (j:=bisect.bisect_left(seq,(x[0]+x[2]-EPS,)))
               and seq[j-1][1]>x[0]+EPS for key,seq in ends.items()):continue
        pitches=set()
        key=(round(x[0],3),x[1])
        if key in seen:continue
        seen.add(key)
        for step in range(0,min(32,int(x[2]/unit))):
            for other,y in starts.get(round((x[0]+unit*step)*24),()):
                if other!=t and y[1]>x[1]:pitches.add(y[1]%12)
        if len(pitches)>=3:
            report('PED',[x],f'低い音を{x[2]:.2f}拍保持。その間に上声で{len(pitches)}種類の音名が出現',True,t)
    # Score-level relations use a single, unambiguous attack in each desk.
    for i,(t,ns) in enumerate(rows):
        if len(ns)<4:continue
        grouped={round(x[0]*24):x for x in ns if not x[3]}
        if not grouped:continue
        order={round(x[0]*24):k for k,x in enumerate(ns)}
        for u,ms in rows[i+1:]:
            if len(ms)<4:continue
            run=[];last=None;kind=None
            def flush():
                if kind and len(run)>=4:
                    tag=(kind,run[0][0],run[-1][0],t)
                    if tag in seen:return
                    seen.add(tag)
                    report(kind,run,f'{len(run)}回の同時発音。'+('二声が逆方向に進行' if kind=='CON' else '音程の種類を保って同方向に進行'),True,t,u)
            for y in ms:
                x=grouped.get(round(y[0]*24))
                if not x or y[3]:
                    flush();run=[];kind=None;last=None;continue
                gap=abs(x[1]-y[1])
                now=None
                if (last and x[0]-last[0][0]<=bar and
                    order[round(x[0]*24)]==order[round(last[0][0]*24)]+1):
                    side=(x[1]-last[0][1])*(y[1]-last[1][1])
                    prev=abs(last[0][1]-last[1][1])
                    if side<0:now='CON'
                    elif side>0:
                        if gap==prev==12:now='OCT'
                        elif gap in (3,4) and prev in (3,4):now='PAR3'
                        elif gap in (8,9) and prev in (8,9):now='PAR6'
                if now!=kind:
                    flush();run=[last[0]] if now else [];kind=now
                if now:run.append(x)
                last=(x,y)
            flush()
    # Beat-entry imitation, comparing four distinct attacks against earlier starts.
    entries=defaultdict(list)
    for t,ns in rows:
        for i in range(len(ns)-3):
            if abs(ns[i][0]/unit-round(ns[i][0]/unit))>.025:continue
            motif=ns[i:i+4]
            if any(a[3] for a in motif) or motif[-1][0]-motif[0][0]>bar*2:continue
            sig=tuple(intervals([x[1] for x in motif]))
            if len(set(sig))<2 or len(set(x[1] for x in motif))<3:continue
            entries[sig].append((motif[0][0],t,motif))
    for items in entries.values():
        same={(t,round(pos*24)) for pos,t,_ in items}
        prior=[]
        for pos,t,ns in sorted(items,key=lambda x:x[0]):
            for prev,u,ms in reversed(prior):
                if pos-prev>2*bar:break
                if t!=u and (t,round(prev*24)) not in same and (u,round(pos*24)) not in same and pos-prev>=unit-.01 and match(ms,ns):
                    tag=('IMIT',t,u,int(pos/bar))
                    if tag not in seen:
                        seen.add(tag)
                        report('IMIT',ms+ns,f'4音の動機を別声部が{pos-prev:.2f}拍後に再現。移調 {ns[0][1]-ms[0][1]:+d} 半音',True,u,t)
                    break
            prior.append((pos,t,ns))
            if len(prior)>24:prior.pop(0)


CHORDS={(0,4,7):'',(0,3,7):'m',(0,4,7,10):'7',(0,3,7,10):'m7',
        (0,4,7,11):'maj7',(0,3,6,10):'m7♭5',(0,5,7):'sus4'}
SPELL=('C','C♯','D','E♭','E','F','F♯','G','A♭','A','B♭','B')

def harmony(tracks,unit,bar,report):
    # Exact pitch-class sets attacked together. Never infer tonality or phrase endings.
    frames=defaultdict(list)
    for i,t in enumerate(tracks):
        for b,d,k,v,ch in t['notes']:
            if ch!=9 and d>=unit*.16:frames[round(b*24)].append((b,k,d,i))
    last=None;older=None
    for values in (frames[k] for k in sorted(frames)):
        pcs={v[1]%12 for v in values}
        if len(pcs)<3 or len(pcs)>4:
            older=last=None;continue
        found=[(root,CHORDS[pattern]) for root in sorted(pcs)
               if (pattern:=tuple(sorted((k-root)%12 for k in pcs))) in CHORDS]
        if len(found)!=1:older=last=None;continue
        base,quality=found[0];name=SPELL[int(base)]+quality
        low=min(values,key=lambda e:e[1])
        now=(base,quality,name,low,sorted({x[3] for x in values}))
        if last and low[0]-last[3][0]<=min(bar,last[3][2]+unit*.38):
            kind='';sequence=[last,now]
            if (base-last[0])%12==5 and last[1] in ('7','') and quality in ('','m','maj7'):
                if last[1]=='7':kind='DOM'
                if older and (older[0]-base)%12==2 and last[3][0]-older[3][0]<=min(bar,older[3][2]+unit*.38):
                    if ((older[1] in ('m','m7') and quality in ('','maj7')) or
                        (older[1]=='m7♭5' and quality=='m')):
                        kind='TWO';sequence.insert(0,older)
            elif base==last[0] and last[1]=='sus4' and quality in ('','m'):
                kind='SUS'
            if kind:
                ids=sorted({i for z in sequence for i in z[4]})
                report(kind,[z[3] for z in sequence],' → '.join(z[2] for z in sequence)+'。同時発音の構成音から推定',True,ids[0],ensemble=ids)
        older,last=last,now

def analyze(tracks,meter):
    """Pure analysis over score notes. Excludes non-pitched MIDI and drum channels."""
    num,den=meter
    bar=num*4/den
    unit=4/den*(3 if den==8 and num>=6 and num%3==0 else 1)
    wanted=[t for t in tracks if not t.get('drum') and t.get('channel')!=9 and t['notes']]
    # Duplicate voices are common in large orchestrations. Work with track indices here.
    result=[];rows=[]
    def report(kind,notes,detail,candidate,tid,extra=None,ensemble=None):
        if not notes:return
        a=notes[0][0];b=max(x[0]+x[2] for x in notes)
        group,title=NAMES[kind]
        ids=ensemble or ([tid] if extra is None else [tid,extra])
        result.append(dict(type=kind,title=title,group=group,candidate=candidate,
            start=int((a+1e-7)//bar),end=max(int(a//bar),int((b-1e-7)//bar)),
            at=a,until=b,who=' × '.join(wanted[i]['name'] for i in ids[:3])+(' ほか' if len(ids)>3 else ''),track=wanted[tid]['id'],
            ids=[wanted[i]['id'] for i in ids],steps=[],desc=detail,points=[x[1] for x in notes[:24]]))
    for i,t in enumerate(wanted):
        ns=stream(t)
        def put(kind,notes,detail,candidate=False):
            report(kind,notes,detail,candidate,i)
        rows.append((i,ns))
        for line in _line(ns,bar):
            motif(line,put)
            melodic(line,put)
        rhythm(ns,unit,put)
    if len(rows)>1:parts(rows,bar,unit,report)
    harmony(wanted,unit,bar,report)
    return result
