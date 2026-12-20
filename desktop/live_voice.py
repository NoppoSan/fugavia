"""Score-driven instruments. The catalogue contains no song identity or executable paths."""
from collections import defaultdict
from dataclasses import dataclass
from types import SimpleNamespace as O
import bisect, math, functools, threading, re, heapq
from library import APP, F, np, must, number

from .orchestra import profiles
from . import instrument_packs as packs
ROOT=profiles.base()
NAMES=dict(bourdon='大鐘・鋳造銅 24モード',bells='管鐘',organ='パイプオルガン',reg='フルート管',ped='ペダル管',
    hps='チェンバロ',grand='グランドピアノ',pno='ピアノ',harp='ハープ',glock='鉄琴',gtr='エレキギター DI（アンプFXが必要）',
    ebass='エレキベース DI',vln='ヴァイオリン',solo='独奏ヴァイオリン',viola='ヴィオラ',vc='チェロ',bass='コントラバス',
    vt='ヴァイオリン トレモロ',atrem='ヴィオラ トレモロ',ct='チェロ トレモロ',vshort='ヴァイオリン 短弓',
    cshort='チェロ 短弓',ashort='ヴィオラ 短弓',vnpl='ヴァイオリン ピチカート',pizz='チェロ ピチカート',
    horn='ホルン',trp='トランペット',bone='トロンボーン',tb='チューバ',stbr='金管アクセント',bsn='ファゴット',
    cl='クラリネット',oboe='オーボエ',flute='フルート',hi='ソプラノ合唱',alt='アルト合唱',ten='テノール合唱',
    lo='バス合唱',choir='女声合唱',lyric='歌声（個別導入）',halo='エアパッド',sub='サブベース',subpedal='低音パルス',
    pulse='パルス',kick='キック',sn='スネア',snlo='フィールドドラム',hat='クローズハット',open='オープンハット',
    bd='大太鼓',timp='ティンパニ',tom='タム',anvil='金床',frame='フレームドラム',tap='ダルブッカ',
    gong='銅鑼',crash='シンバル',splash='スプラッシュ',rev='逆シンバル',tick='時計',shaker='シェイカー',
    tamb='タンバリン',mark='ベルツリー',boom='インパクト')
VOWELS=('ah','oh','oo','eh','ee')
ART=('auto','lead','legato','marc','hit','trem','pad','mute','open','tight','single','open_single')
PERC='sn kick snlo hat open bd tom anvil frame tap gong crash splash rev tick shaker tamb mark boom'.split()
def catalog(p):
    available=profiles.available()
    items={}
    for k,name in NAMES.items():
        if k not in available:continue
        knobs=[p('response','強弱の感度',10,200,100,1,'%')]
        if k=='bourdon':
            knobs.extend([p('body','基音と低い響き',10,190,100,1,'%'),p('tierce','短三度の倍音',0,160,100,1,'%'),
                          p('clapper','打子',0,200,100,1,'%'),p('sustain','金属の減衰時間',10,170,100,1,'%')])
        elif k=='lyric':
            knobs.extend([p('singer','声域 0高〜3低',0,3,0),p('vowel','母音 0譜面 1a 2o 3u 4e 5i',0,5,0),
                          p('steps','合成精度',6,24,18)])
        else:
            knobs.extend([p('players','奏者数',1,8,1),p('spread','音程のばらつき',0,12,2,.1,'cent'),
                          p('timing','発音の揺れ',0,32,1 if k in PERC else 4,.1,'ms'),
                          p('gate','音価',10,190,100,1,'%')])
            if k in ('hi','alt','ten','lo'):knobs.append(p('vowel','母音 0譜面 1a 2o 3u 4e 5i',0,5,0))
            elif k=='gtr':knobs.append(p('strum','0譜面 1単弦 2開放 3ミュート 4和音',0,4,0))
            elif k not in PERC:
                knobs.extend([p('art','0自動 1主奏 2連奏 3強奏 4短音 5トレモロ 6持続',0,6,0),
                              p('bow','連結の強さ',0,100,0,1,'%')])
        items['live_'+k]=dict(name='演奏　'+name,kind='instrument',format='player',vendor='Fugavia',params=knobs,drum=k in PERC)
    for key, pack in packs.scan().items():
        items['live_'+key]=dict(name=pack['name'],kind='instrument',format='player',vendor='Fugavia',
            params=[p('response','強弱の感度',10,200,100,1,'%'),p('gate','音価',10,190,100,1,'%')],
            drum=pack['kind']=='percussion')
    return items

def validate(t):
    tags=t.get('phrasing',[])
    must(type(tags) is list and len(tags)<=300000)
    for b,n,style,ms,g,tune in tags:
        must(number(b,0,1e6) and type(n) is int and 0<=n<=127 and type(style) is str
             and re.fullmatch('[a-z_]{0,24}',style) and number(ms,-500,500) and number(g,0,5)
             and type(tune) is int and -127<=tune<=127,'奏法データの値を確認してください')
    last=-1
    for b,v in t.get('faderCurve',[]):
        must(number(b,0,1e6) and b>last and number(v,-96,24),'フェーダーの変化点を確認してください')
        last=b

@dataclass(frozen=True)
class Event:
    start:int
    frames:int
    pitch:int
    velocity:float
    style:str
    prev:bool
    after:bool
    take:int
    space:int
    shift:int

def events(track,tm,p,k):
    tags={(b,n):(s,ms,g,q) for b,n,s,ms,g,q in track.get('phrasing',[])}
    pedal=[];held=False
    for b,v in track.get('cc',{}).get('64',[]):
        if (v>=64)!=held:held=not held;pedal.append(b)
    rows=sorted(track['notes'],key=lambda n:n[0])
    for j,(b,d,n,v,ch) in enumerate(rows):
        style,ms,g,tune=tags.get((b,n),('',0.,1.,0))
        a=tm.sec(b);stop=tm.sec(b+d)
        prev=j>0 and a-tm.sec(rows[j-1][0]+rows[j-1][1])<.08
        nxt=tm.sec(rows[j+1][0]) if j+1<len(rows) else stop+1
        after=nxt-stop<.08
        if pedal and k not in PERC:
            ix=bisect.bisect_right(pedal,b+d)
            if ix%2 and ix<len(pedal):stop=max(stop,tm.sec(min(pedal[ix],b+d+24)))
        if k in PERC:n=60 if not tune else n+tune
        vel=(v/96)**(.01*p['response'])*g
        gate=p.get('gate',100)/100
        yield Event(round(a*F),max(442,round((stop-a)*F*gate)),int(min(127,max(0,n))),vel,
                    style,prev,after,j%24,round(max(nxt-a,.018)*F),round(F*ms/1000))

def subpedal(p,d):
    t=np.arange(round(F*d),dtype='f')/F
    env=np.interp(t/d,[0,.011,.07,.23,.42,.488,.51,.67,.81,.987,1],[0,1,.91,.55,.69,.39,.72,.62,.51,.35,0])
    x=t*2*np.pi*440*2**((p-69)/12)
    y=(np.sin(x)+.35*np.sin(2*x)+.12*np.sin(3*x))*env
    return np.column_stack((y,y)).astype('f'),0.

_bell_locks=[threading.Lock() for _ in range(32)]

def _resonance(p,pitch,take):
    from .orchestra import bronze
    key=(take%3,pitch,*(p[z]*.01 for z in ('body','tierce','clapper','sustain')))
    # A seek, an MCP measurement and the prefetch thread can request the
    # same mode bank at once. Compute a given dry strike only once.
    with _bell_locks[hash(key)%len(_bell_locks)]:
        return bronze.bell(*key)

def generate(k,p,e):
    from .orchestra import stage as st, section as sec, backline as kit, nave, pickup
    n=e.pitch;d=min(20.,e.frames/F);v=e.velocity
    if k=='bourdon':
        x=_resonance(p,n,e.take)
        return np.asarray(x*(v*.10),'f'),0
    if k=='subpedal':
        a,_=subpedal(n,d)
        return a*(v*.1),0
    rows=[];layers=round(p['players'])
    for idx in range(layers):
        pl=st.Player(O(idx=177*e.take+idx*933+n))
        pl.rr=defaultdict(lambda:(e.take+idx)%4)
        rand=pl.r.uniform
        style=ART[round(p['art'])] if p.get('art') else e.style
        a=style or 'auto'
        if a in ('auto','lead','arc','sing','link','swell'):
            a='legato' if e.prev or a=='link' else 'pad' if a=='swell' else 'lead'
        z=O(inst=k,nn=n,style=a,vol=v*(.74 if idx else 1.))
        if k=='gtr':
            a=[style if style in ART[7:] else 'open_single','open_single','open','single','tight' if d<.09 else 'mute' if d<.24 else 'open'][round(p['strum'])]
            y,anchor=pickup.di(n,a,d,e.space/F if a not in ('single','open_single') else d+.2,e.take+idx,1.)
        elif k=='ebass':y,anchor=kit.electric(pl,z,d)
        elif k in ('kick','sn'):
            y,anchor=kit.kit(pl,z)
            if k=='kick':
                t=np.arange(len(y),dtype='f')/F
                y+=(np.sin(2*np.pi*(54*t+1.32*(1-np.exp(-87*t))))*.76*np.exp(-12.5*t))[:,None]
        elif k=='grand':
            y,anchor=sec.sound(pl,'pno',n,d,v,a,e.take);y*=1/.112
        elif k in ('hi','alt','ten','lo'):
            vowel=VOWELS[round(p['vowel'])-1] if p['vowel'] else style if style in VOWELS else 'ah'
            if not p['vowel'] and idx==1:vowel='oh' if vowel=='ah' else 'ah'
            if not p['vowel'] and idx==2 and k in ('hi','lo'):vowel='oo'
            dyn=np.interp(np.linspace(0,1,48),[0,.2,.59,.93,1],[67,82,98,83,69])*(.68+.32*v)+rand(-5,5)
            y,anchor=nave.voice(pl,z,d,dyn,e.prev or d<.27,vowel)
        elif k in ('vln','viola','vc','bass','solo','horn','oboe','flute') and a not in ('hit','trem','marc') and p.get('bow',0)>0:
            part,anchor=sec.bow(pl,k,n,d,v,e.prev,e.after,'section',idx+1)
            y=np.repeat(part[:,None],2,axis=1)
            if p['bow']<100:
                base,lag=pl.note(z,d)
                left=max(0,round((anchor-lag)*F));off=max(0,round((lag-anchor)*F))
                count=min(len(base)-off,len(y)-left)
                if count>0:
                    mix=p['bow']*.01
                    y*=mix;y[left:left+count]+=base[off:off+count]*(1-mix)
        elif a in ('hit','trem') and k in ('horn','trp','bone','vln','vc','viola'):
            y,anchor=sec.sound(pl,k,n,d,v,a,e.take+idx)
        else:y,anchor=pl.note(z,d)
        y=st.stereo(y)
        if k in ('cshort','ashort','vshort') or (a=='hit' and k in ('vln','viola','vc')):
            dt=np.arange(len(y),dtype='f')/F-anchor
            y*=(np.exp(-np.maximum(dt-min(.128,d*.78),0)/.025)*(.88+.29*np.exp(-((dt-.016)/.023)**2)))[:,None]
            anchor+=.011
        if layers>1:
            cents=(idx-(layers-1)*.5+rand(-.21,.21))*p['spread']
            ratio=2**(cents/1200)
            if ratio!=1:y=sec.shift(y,ratio);anchor/=ratio
        offset=round((rand(-1,1)*p['timing']*.001-anchor)*F)
        rows.append((y,offset))
    at=min(b for _,b in rows)
    z=np.zeros((max(b+len(y) for y,b in rows)-at,2),'f')
    for y,b in rows:z[b-at:b-at+len(y)]+=y
    z*=.10*v/math.sqrt(layers)*(1 if k in PERC else 10**(-.12*max(0,n-67)/20))
    return z,at

def phrases(notes):
    """Separate simultaneous singers, then keep legato and consonants in context."""
    lanes=[]
    for e in notes:
        lane=next((q for q in lanes if q[-1].start+q[-1].frames<=e.start+round(.022*F)),None)
        if lane is None:lane=[];lanes.append(lane)
        lane.append(e)
    for lane in lanes:
        part=[]
        for e in lane:
            if part and (e.start-part[-1].start-part[-1].frames>.32*F or
                         e.start+e.frames-part[0].start>12*F or len(part)>=36):
                yield tuple(part);part=[]
            part.append(e)
        if part:yield tuple(part)

def song_voice(p,seq):
    from .orchestra import cantus
    a=seq[0].start;index=round(p['vowel'])
    rows=[(e.start-a,min(20*F,max(e.frames,round(.05*F))),e.pitch,
           'aouei'[index-1] if index else e.style or 'a') for e in seq]
    y=cantus.sing(rows,round(p['singer']),round(p['steps']))
    pos=np.arange(len(y),dtype='f')-round(.31*F)
    gain=np.interp(pos,[e.start-a for e in seq],[e.velocity for e in seq])
    return np.repeat((y*(gain*.1).astype('f'))[:,None],2,axis=1),-round(.31*F)

class SustainedNote:
    """A seekable sequence of overlapping slices. Only one short seed waveform is stored."""
    width = round(.080*F)
    theta = np.linspace(0, np.pi/2, width, dtype='f')[:, None]
    fade_in, fade_out = np.sin(theta), np.cos(theta)

    def __init__(self, wave, extra):
        # Keep the attack and the complete release. Repeat only the stable middle of the note.
        # A remainder shorter than the crossfade belongs to the previous span.
        self.wave = wave
        self.frames = len(wave)+extra
        stop = 19*F+extra
        cycle = range(19*F, stop-self.width+1, 10*F)
        self.edges = (0, *cycle, stop, self.frames)
        self.origins = (0,) + (5*F,)*len(cycle) + (19*F,)

    def __len__(self):
        return self.frames

    def __getitem__(self, section):
        start, end, step = section.indices(self.frames)
        if step != 1:
            raise ValueError('Only consecutive frames can be rendered')
        block = np.empty((max(0,end-start), 2), 'f')
        i = bisect.bisect_right(self.edges, start)-1
        pos = start
        while pos < end:
            boundary = self.edges[i+1]
            stop = min(boundary, end)
            src = self.origins[i]+pos-self.edges[i]
            block[pos-start:stop-start] = self.wave[src:src+stop-pos]
            # Use absolute sample positions so a seek inside a fade is identical to a full render.
            left = max(pos, boundary-self.width)
            if i+1 < len(self.origins) and left < stop:
                incoming = self.origins[i+1]+left-boundary
                gains = slice(self.width+left-boundary, self.width+stop-boundary)
                out = block[left-start:stop-start]
                out *= self.fade_out[gains]
                out += self.wave[incoming:incoming+len(out)]*self.fade_in[gains]
            pos = stop
            i += 1
        return block


def sustained(k, pack):
    if pack:
        return pack['kind'] in ('sustain','choir')
    from .orchestra import stage
    return k in stage.sus or k in ('hi','alt','ten','lo','halo','sub','subpedal','lyric')


class Voice:
    def __init__(self,t,tm,d):
        from equipment import values
        validate(t)
        self.params=values(d,t.get('voiceParams',{}));self.k=t['voice'][5:]
        self.events=defaultdict(list)
        self.is_word=self.k=='lyric'
        self.pack=packs.scan()[self.k] if self.k.startswith('pack_') else None
        self.queue=[]
        self.lock=threading.Lock()
        self.cache={}
        self.end=0
        self.controls={}
        self.dead=False
        for k,pts in t.get('cc',{}).items():
            if k in ('1','11') and pts:
                self.controls[k]=([round(tm.sec(b)*F) for b,v in pts],[v for b,v in pts])
        rows=list(events(t,tm,self.params,self.k))
        for seq in (phrases(rows) if self.is_word else ((q,) for q in rows)):
            e=seq[0]
            hold=seq[-1].start+seq[-1].frames
            stop=(e.start+17*F if self.k=='bourdon' else max(hold+2*F,e.start+3*F))+e.shift
            # The clapper has no preroll. Pulling a future strike into the
            # current callback can stall the transport one second early.
            start=e.start+e.shift-(0 if self.k=='bourdon' else F)
            self.end=max(self.end,stop)
            self.queue.append((start,stop,seq))
            for sec in range(start//F,stop//F+1):self.events[sec].append((start,stop,seq))
        self.queue.sort(key=lambda x:x[0])
    def synth(self,seq):
        row=self.cache.get(seq)
        if row is not None:return row
        with self.lock:
            row=self.cache.get(seq)
            if row is None:
                e=seq[0]
                if self.is_word:y,off=song_voice(self.params,seq)
                elif self.pack:y,off=packs.render(self.pack,e)
                else:y,off=generate(self.k,self.params,e)
                loop = (len(seq)==1 and e.frames>20*F and len(y)>=19*F
                        and sustained(self.k,self.pack))
                # Leave peak headroom for equal-power overlap of coherent voices.
                # Apply one gain to the entire dry note to preserve its dynamic envelope.
                ceiling = .98/math.sqrt(2) if loop else .98
                peak = float(np.abs(y).max(initial=0))
                if peak>ceiling:
                    y = y*(ceiling/peak)
                if loop:
                    y = SustainedNote(y,e.frames-20*F)
                row=(y,e.start+e.shift+off)
                self.cache[seq]=row
            return row
    def render(self,start,count):
        end=start+count;self.until=end
        y=np.zeros((count,2),'f')
        for sec in range(start//F,(end-1)//F+1):
            for a,b,seq in self.events.get(sec,()):
                if (sec!=start//F and a<sec*F) or b<=start or a>=end:continue
                wave,at=self.synth(seq)
                left=max(at,start);right=min(at+len(wave),end)
                if right>left:y[left-start:right-start]+=wave[left-at:right-at]
        if len(self.cache)>32:
            with self.lock:
                for key,(wave,at) in list(self.cache.items()):
                    if at+len(wave)+2*F<start or at>end+20*F:del self.cache[key]
        if self.controls and np.any(y):
            times=np.arange(start,end)
            if '11' in self.controls:
                curve=np.interp(times,*self.controls['11'],left=99)
                y*=((curve/99)**1.33).astype('f')[:,None]
            if '1' in self.controls:
                mod=np.interp(times,*self.controls['1'],left=0)
                y*=(1+.055*(mod/127)*np.sin(times*(2*np.pi*5.3/F))).astype('f')[:,None]
        return y

def warm_resonators(doc,stop):
    """Prepare a bounded number of built-in dry strikes around the opening cursor.

    Never load a plug-in or a song-supplied path while opening a file.
    """
    parts=[t for t in doc.get('tracks',()) if t.get('voice')=='live_bourdon'
           and not t.get('mute') and t.get('mode')=='midi' and t.get('notes')]
    if not parts or stop.is_set():return
    import library,equipment
    device=catalog(equipment.param).get('live_bourdon')
    if not device:return
    tm=library.Tempo(doc)
    current=tm.sec(doc.get('view',{}).get('cur',0))
    nearby={}
    for t in parts:
        params=equipment.values(device,t.get('voiceParams',{}))
        for j,n in enumerate(sorted(t['notes'],key=lambda r:r[0])):
            if stop.is_set():return
            offset=tm.sec(n[0])-current
            distance=abs(offset)+(1e8 if offset < -17.5 else 0)
            key=(n[2],j%3,*(params[z] for z in ('body','tierce','clapper','sustain')))
            if key not in nearby or distance<nearby[key][0]:
                nearby[key]=(distance,params,n[2],j)
    for _,p,pitch,take in sorted(nearby.values(),key=lambda x:x[0])[:16]:
        if stop.is_set():return
        _resonance(p,pitch,take)

def prime(strips,at,end,stop):
    """Prefetch in musical time, without blocking play on the next bars."""
    voices=[s.performance for s in strips if isinstance(s.performance,Voice)]
    if not voices or stop.is_set():return
    for v in voices:v.until=at
    def upcoming(v):
        for a,b,seq in v.queue:
            if a>=end or v.dead or stop.is_set():return
            if b>at:yield a,b,v,seq
    def later():
        for a,b,v,seq in heapq.merge(*(upcoming(v) for v in voices),key=lambda e:e[0]):
            while a>v.until+7*F:
                if v.dead or stop.wait(.04):return
            if v.dead or stop.is_set():return
            if b>v.until:v.synth(seq)
    worker=threading.Thread(target=later,daemon=True,name='score-prefetch')
    worker.start()
    return worker
