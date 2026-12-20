"""Block-based stereo playback and offline print use the same engine."""
from library import *
import functools,equipment,rack
from rack import native
from desktop import palette, timbres, resonators, bronze
from scipy import signal
from collections import defaultdict
BANK=load(APP/'instruments/bank.json') if (APP/'instruments/bank.json').exists() else {}
LAYERS=palette.available(BANK)
VOICES={'pno':'ピアノ','vln':'弦楽合奏','vc':'チェロ','horn':'ホルン','bass':'低弦','flute':'フルート','vshort':'短い弦','harp':'ハープ','hps':'チェンバロ','pizz':'ピッツィカート','organ':'オルガン','bells':'ベル','timp':'ティンパニ','kit':'ドラム','guitar':'プラック','pad':'シンセパッド','lead':'リード','choir':'合唱ガイド'}
VOICES.update(timbres.LABELS)
VOICES.update(resonators.LABELS)
def db(x):return 10**(x/20)
@functools.lru_cache(maxsize=80)
def sample(raw,stereo=False):
    p=APP/'instruments'/raw
    must(p.resolve().is_relative_to(APP/'instruments'))
    if raw.startswith('palette/'):
        must(hashlib.sha256(p.read_bytes()).hexdigest()==p.stem,'追加音源の検証に失敗しました')
    x,sr=sf.read(p,dtype='float32',always_2d=True)
    if stereo:
        level=np.max(np.abs(x),axis=1)
        mx=max(.0001,float(level.max()))
        onset=np.flatnonzero(level>.035*mx)
        x=x[max(0,int(onset[0] if len(onset) else 0)-int(sr*.006)):]
        x/=max(float(np.percentile(abs(x[::10]),98)),mx*.27)
        return tuple(np.ascontiguousarray(x[:,i]) for i in range(min(2,x.shape[1]))),sr
    x=x.mean(axis=1);mx=max(.0001,float(abs(x).max()))
    on=np.flatnonzero(abs(x)>.035*mx)
    x=x[max(0,int(on[0] if len(on) else 0)-int(sr*.006)):]
    x=x/np.maximum(np.percentile(abs(x[::10]),98),mx*.27)
    return x,sr
def choose(v,n):
    if v=='kit':v='bd' if n in [35,36] else 'sn' if n in [37,38,40] else 'hat' if n in [42,44] else 'open' if n==46 else 'crash' if n>=49 else 'tom'
    return v
def layer(tone,key,path,vel,take):
    style='rr' if take%2 and tone=='vshort' else 'ff' if vel>=88 else 'pp' if vel<=72 else ''
    return LAYERS.get((tone,key,style),path)
def pitched(v,n,dur,offset,count,extra=None,params=None,vel=100,stereo=False,take=0):
    if v==bronze.KEY:
        y=bronze.section(n,take,dur,offset,count,equipment.values(equipment.INSTRUMENTS[v],params or {}))
        return y if stereo else y.mean(1)
    if extra:return rack.sample_voice(extra,params,n,vel,count,offset,dur,take,stereo)
    if v=='kit' and choose(v,n) not in BANK:v='rockkit'
    if v in resonators.PATCHES:
        pair=resonators.voice(v,n,int(vel>=62)+int(vel>=94),take%3)
        chans=[rack.voice(count,c,1,n,offset,dur,0,.001,.23) for c in pair]
        return np.column_stack(chans) if stereo else .5*(chans[0]+chans[1])
    if v in timbres.PATCHES:
        synth=timbres.sound(v,n,dur,offset,count,vel,take)
        return np.column_stack((synth,synth)) if stereo else synth
    tone=choose(v,n)
    pluck=tone in ('pno','harp','hps','pizz','vshort','guitar','bells','timp')
    drum=v=='kit'
    att=.0016 if pluck or drum else .026
    rel=.4 if drum else .22 if pluck else .13
    y=None;step=0;first=last=xf=0
    if tone in BANK:
        key,path,*_=min(BANK[tone],key=lambda x:abs(x[0]-(n if not drum else 60)))
        if stereo:
            channels,sr=sample(layer(tone,key,path,vel,take),True)
            y=channels[0]
            rel=.78 if tone=='timp' else .46 if tone in ('pno','harp','bells') else rel
        else:y,sr=sample(path)
        step=sr/F*(1 if drum else 2**((n-key)/12))
        if not pluck and not drum and len(y)>.6*sr:
            last=int(len(y)*.74);first=last-int(len(y)*.46);xf=int(min(.042*sr,.1*(last-first)))
    kind=1 if drum else 2 if v=='guitar' else 3 if v in ('choir','pad') else 0
    if stereo:
        sides=[rack.voice(count,ch,step,n,offset,dur,kind,att,rel,first,last,xf) for ch in channels]
        return np.column_stack([sides[0],sides[-1]])
    return rack.voice(count,y,step,n,offset,dur,kind,att,rel,first,last,xf)
def piano_note(v,pitch,dur=.63,params=None):
    must(v in VOICES or v in equipment.devices(),'指定された音源が見つかりません')
    t=track('Preview',0,v);t['expressive']=True;t['notes']=[[0,dur*2,int(pitch),95,0]];t['voiceParams']=params or {}
    p=create('Preview');p['tracks']=[t]
    with Mixer(validate(p)) as mix:return mix.render(0,round(F*(dur+.25)))[0]
def read_frames(path,at,count,reverse=False):
    if count<=0:return np.zeros((0,2),'f')
    with sf.SoundFile(path) as f:
        sfactor=f.samplerate/F
        pos=max(0,round(at*sfactor));srcn=round(count*sfactor)
        if pos>=len(f):return np.zeros((count,2),'f')
        f.seek(pos)
        y=f.read(srcn,dtype='float32',always_2d=True,fill_value=0)
    if len(y)==0:return np.zeros((count,2),'f')
    if sfactor!=1:
        x=np.arange(count)*sfactor
        y=np.column_stack([np.interp(x,np.arange(len(y)),c)for c in y.T]).astype('f')
    if y.shape[1]==1:y=np.repeat(y,2,1)
    return y[::-1].copy() if reverse else y
class Strip:
    def __init__(self,p,t,tm,dbase=None):
        self.track=t;self.tm=tm;self.vol=db(t['vol']);self.pan=t['pan']
        self.mode=t['mode'];self.voice=t['voice']
        if dbase is None:dbase=equipment.devices()
        self.rack=rack.Rack(t,tm,dbase)
        self.extra=dbase.get(self.voice)
        self.performance=None
        from desktop import live_voice, mix_bus
        self.curve=mix_bus.curve(t,tm)
        # Retain the score and any linked recording when only the instrument is missing.
        self.missing_voice=self.voice not in VOICES and self.extra is None
        if self.mode!='audio' and self.extra and self.extra.get('format')=='player':
            self.performance=live_voice.Voice(t,tm,self.extra)
        self.stereo=bool(t.get('expressive') and not self.extra and (self.voice in BANK or
                         (self.voice=='kit' and all(v in BANK for v in ('bd','sn','hat','open','crash','tom')))))
        if self.voice in resonators.PATCHES:self.stereo=True
        self.bronze=self.voice==bronze.KEY and self.mode!='audio'
        if self.bronze:
            self.stereo=True
            self.strike=bronze.source(p,t)
            self.params=equipment.values(equipment.INSTRUMENTS[bronze.KEY],t.get('voiceParams',{}))
        if self.extra and self.extra['format'] in ('sample','sfz'):
            self.extra=dict(self.extra)
            self.stereo=True
        self.inst=None
        if self.mode=='midi' or (self.mode!='audio' and t.get('zones')):
            if self.extra and self.extra['format'] in equipment.EXTERNAL:self.inst=rack.Instrument(self.extra,t,tm)
        self.clips=[]
        for c in t['clips']:
            self.clips.append((round(tm.sec(c['at'])*F),round(c['len']*F),media(p['id'],c['src']),round(c['start']*F),c))
        self.zones=[(round(tm.sec(a)*F),round(tm.sec(b)*F))for a,b in t.get('zones',[])]
        self.intervals=defaultdict(list)
        self.cc={}
        cc=t.get('cc',{})
        for control in ['11','1']:
            if not cc.get(control):continue
            points=cc[control]
            self.cc[control]=(np.array([round(tm.sec(p)*F) for p,v in points]),np.array([v/127 for p,v in points],'f'))
        pedal=cc.get('64',[])
        switches=[];held=False
        for when,val in pedal:
            if (val>=64)!=held:held=not held;switches.append(when)
        if self.mode=='midi' or (self.mode!='audio' and self.zones):
            if self.performance or self.missing_voice:return
            repeats=defaultdict(int)
            art=(self.extra or {}).get('switches',{})
            selected={}
            notes=t['notes']
            if art:notes=sorted(notes,key=lambda e:(e[0],str(e[2]) not in art))
            for take,(b,d,n,v,ch) in enumerate(notes):
                if str(n) in art:
                    selected[ch]=n
                    continue
                sw=selected.get(ch,(self.extra or {}).get('defaultSwitch'))
                if self.extra or self.voice in resonators.PATCHES:
                    take=repeats[n,sw];repeats[n,sw]+=1
                start=round(tm.sec(b)*F);end=round(tm.sec(b+d)*F)
                if switches and not t.get('drum'):
                    j=bisect.bisect_right(switches,b+d)
                    if j%2 and j<len(switches):end=max(end,round(tm.sec(min(switches[j],b+d+24))*F))
                length=end-start
                tail=.8 if self.stereo and self.voice in ('pno','harp','bells','bronze','timp') else .41 if self.voice in ('kit','taiko') or self.voice in timbres.KITS else .24
                if self.extra and self.extra['format']=='sfz':
                    if not hasattr(self,'release'):
                        self.release=max(r.get('ampeg_release',.2) for r in self.extra['regions'])
                    tail=max(tail,self.release)
                end+=round(F*tail)
                if self.mode!='midi' and not any(start<y and end>x for x,y in self.zones):continue
                for s in range(start//F,end//F+1):self.intervals[s].append((start,end,length,n,v,take,sw))
    def preload(self,at,until,stop):
        # Prime nearby attacks before opening the device. Prefetch the rest in the background.
        if not self.bronze:return
        rows={}
        for sec in sorted(self.intervals):
            if sec<at//F or sec>until//F:continue
            for start,end,_,key,vel,take,sw in self.intervals[sec]:
                if start<until and end>at:rows.setdefault((key,take%3),start)
        def load(rows):
            for key,take in rows:
                if stop.is_set():break
                bronze.strike(key,take,tuple(sorted(self.params.items())),self.strike,self.track.get('strikeHz',130.81))
        keys=list(rows)[:20]
        load([k for k in keys if rows[k]<at+2*F][:6])
        later=[k for k in keys if rows[k]>=at+2*F]
        if later:threading.Thread(target=load,args=(later,),daemon=True).start()
    def close(self):
        self.rack.close()
        if self.inst:self.inst.close()
        if hasattr(self.performance,'dead'):self.performance.dead=True
    def render(self,start,count):
        y=self.rack.apply(self.raw(start,count),start)
        for a,b,g in self.track.get('automation',[]):
            l,r=self.tm.sec(a)*F-start,self.tm.sec(b)*F-start
            if l<count and r>0:native.fv_gain(y,count,l,r,db(g))
        if self.curve:self.curve(y,start)
        native.fv_pan(y,count,self.vol,self.pan)
        return y
    def raw(self,start,count):
        if self.performance and self.mode=='midi':return self.performance.render(start,count)
        end=start+count
        y=np.zeros((count,2),'f')
        if self.mode!='midi':
            for at,n,path,off,c in self.clips:
                l=max(at,start);r=min(at+n,end)
                if r<=l:continue
                rev=c.get('reverse',False)
                z=read_frames(path,off+((at+n-r)if rev else l-at),r-l,rev)
                f1=max(.001,c.get('in',0))*F;f2=max(.002,c.get('out',0))*F
                if l-at<f1 or at+n-r<f2:
                    x=np.arange(l-at,r-at,dtype='f')
                    z*=np.clip(np.minimum(x/f1,(n-x)/f2),0,1)[:,None]
                y[l-start:r-start]+=z*db(c.get('gain',0))
        if self.mode=='audio' or (self.mode!='midi' and not self.zones):return y
        if self.mode!='midi':
            windows=[(l,r)for l,r in self.zones if l<end and r>start]
            if not windows:return y
        if self.performance:ext=self.performance.render(start,count)
        if self.inst:
            ext=self.inst.process(start,np.zeros_like(y))
            if self.mode=='midi':return ext
        midi=np.zeros((count,2) if self.stereo else count,'f')
        for sec in (() if self.inst or self.performance else range(start//F,(end-1)//F+1)):
            for a,b,n,key,vel,take,sw in self.intervals.get(sec,[]):
                if a<sec*F and sec!=start//F:continue
                l,r=max(a,start),min(b,end)
                if l>=r:continue
                v=(vel/100)**1.42*.125
                params=self.track.get('voiceParams',{})
                if sw is not None:params=dict(params,_switch=sw)
                if self.bronze:
                    midi[l-start:r-start]+=bronze.section(key,take,n/F,l-a,r-l,self.params,
                                                         self.strike,self.track.get('strikeHz',130.81))*v
                    continue
                midi[l-start:r-start]+=pitched(self.voice,key,n/F,l-a,r-l,self.extra,params,vel,self.stereo,take)*v
        if self.cc and np.any(midi):
            x=np.arange(start,end)
            for k,(at,levels) in self.cc.items():
                curve=np.interp(x,at,levels,left=1 if k=='11' else 0)
                if k!='11':curve=1+.085*curve*np.sin(x*(2*np.pi*5.3/F))
                midi*=curve[:,None] if self.stereo else curve
        if self.mode=='midi':return midi if self.stereo else np.column_stack([midi,midi])
        mask=np.zeros(count,'f')
        for a,b in windows:
            x=np.arange(start,end)
            mask=np.maximum(mask,np.clip(np.minimum(x-a,b-x)/min(.024*F,max(1,(b-a)/3)),0,1).astype('f'))
        return y*(1-mask[:,None])+(ext if self.inst or self.performance else midi if self.stereo else midi[:,None])*mask[:,None]*self.track.get('guideGain',.52)
class Mixer:
    def __init__(self,p,ref=-1,metronome=False,*,devices=None):
        self.output=None;self.lock=threading.RLock();self.strips=[];self.rack=None;self.last=time.monotonic()
        self.p=p;tm=self.tm=Tempo(p)
        self.end=duration(p);self.master=db(p.get('master',0));self.click=metronome
        self.ref=None
        if ref>=0:
            r=p['references'][ref];self.end=r['len'];self.ref=media(p['id'],r['src']);self.refscale=r.get('scale',1);return
        solo=any(t['solo'] for t in p['tracks'])
        # An offline read can pin the exact device catalog it has checked.
        dbase=equipment.devices() if devices is None else devices
        self.rack=rack.Rack(p,tm,dbase)
        self.strips=[Strip(p,t,tm,dbase) for t in p['tracks'] if (t['solo'] if solo else not t['mute'])]
        from desktop import mix_bus
        self.buses=mix_bus.Console(p,self.strips,tm,dbase)
        self.outro=0
        finishing=self.buses.mastering.p if self.buses.mastering else {}
        # Imported scores may already have a written release. Only extend them for later events.
        if (p.get('scoreEnd',0) and finishing.get('scoreTail',0)>=.5 and
                self.end<=p['scoreEnd'] and p['tracks'] and
                all(t['mode']=='midi' and t['voice'].startswith('live_') and not t['clips'] for t in p['tracks'])):
            last=max((tm.sec(n[0]+n[1]) for t in p['tracks'] for n in t['notes']),default=0)
            self.outro=min(finishing['fadeOut'],max(0,self.end-last-.01))
        elif self.end:
            self.end=max(self.end,max((getattr(s.performance,'end',0)/F for s in self.strips if isinstance(s.performance,mix_bus.LiveVoice)),default=0))
            self.end+=min(36,self.buses.tail+self.rack.tail+max((s.rack.tail for s in self.strips),default=0))
    def close(self):
        with self.lock:
            if self.output:self.output.close();self.output=None
            if self.rack:self.rack.close()
            if hasattr(self,'buses'):self.buses.close()
            for s in self.strips:s.close()
    def __enter__(self):return self
    def __exit__(self,*args):self.close()
    def render(self,start,n):
        with self.lock:
            self.last=time.monotonic()
            if self.ref is None and self.buses.mastering:
                y,levels=self.buses.mastering.render(self._render,start,n,self.master)
                if self.outro and start+n>=(self.end-self.outro)*F:
                    pos=np.maximum(0,np.minimum(1,(round(self.end*F)-1-np.arange(start,start+n))/(self.outro*F)))
                    y*=np.sin(pos*np.pi*.5).astype('f')[:,None]**2
                return y,levels
            return self._render(start,n)
    def _render(self,start,n):
        levels={}
        if self.ref:return read_frames(self.ref,start,n)*self.refscale,levels
        x=np.zeros((n,2),'f')
        self.buses.start(start,n)
        for s in self.strips:
            y=s.render(start,n)
            levels[s.track['id']]=native.fv_sum(self.buses.feed(s,y,x),y,n)
        self.buses.apply(x,start)
        if self.click:
            num,den=self.p['meter'];step=4/den
            for i in range(max(0,math.floor(self.tm.beat((start-2205)/F)/step)),math.ceil(self.tm.beat((start+n)/F)/step)):
                a=round(self.tm.sec(i*step)*F)-start
                l=max(0,a);r=min(n,a+2205)
                if l<r:
                    t=np.arange(l-a,r-a)/F
                    x[l:r]+=(np.sin(t*2*np.pi*(1190 if i%num==0 else 820))*np.exp(-t*97)*.18)[:,None]
        self.rack.apply(x,start)
        if not self.buses.mastering:native.fv_master(x,n,self.master)
        return x,levels
def peak_data(i,src):
    p=media(i,src)
    must(p.is_file())
    tag=hashlib.sha256(f'{src}/{p.stat().st_size}/{p.stat().st_mtime_ns}'.encode()).hexdigest()[:24]
    cached=inside(i,'cache',tag+'.pk')
    if cached.exists():return cached.read_bytes()
    with sf.SoundFile(p) as f:
        step=max(int(f.samplerate/65),math.ceil(len(f)/80000))
        rows=[]
        while True:
            y=f.read(step*384,dtype='float32',always_2d=True)
            if not len(y):break
            a=abs(y).max(1);a=np.pad(a,(0,(-len(a))%step)).reshape(-1,step)
            rows.append(a.max(1))
    peak=np.concatenate(rows)
    output=np.clip(peak*255,0,255).round().astype('uint8').tobytes()
    atomic(cached,output);return output
def pitch_estimate(p,tid,a,b):
    # Estimate one predominant pitch per hop, for single notes or monophonic recordings.
    tm=Tempo(p)
    t=next(x for x in p['tracks'] if x['id']==tid)
    must(t['clips'] and tm.sec(b)-tm.sec(a)<=30,'単音の録音から30秒以内を選択してください')
    st=Strip(p,{**t,'mode':'audio'},tm)
    y=st.raw(round(tm.sec(a)*F),round((tm.sec(b)-tm.sec(a))*F)).mean(1)
    x=signal.resample_poly(y,1,4);sr=F/4
    hop=256;size=1024
    threshold=max(1e-5,np.max(np.abs(x))*.028)
    notes=[]
    for pos in range(0,len(x)-256,hop):
        g=x[pos:pos+size].astype('d')
        g-=np.mean(g)
        if np.mean(g*g)**.5<threshold:continue
        corr=signal.correlate(g,g,'full',method='fft')[len(g)-1:]
        corr/=max(corr[0],1e-12)
        peaks=signal.find_peaks(corr[:int(sr/49)],height=.54)[0]
        peaks=peaks[peaks>=sr/1500]
        if not len(peaks):continue
        k=peaks[np.flatnonzero(corr[peaks]>.91*corr[peaks].max())[0]]
        shift=.5*(corr[k-1]-corr[k+1])/(corr[k-1]-2*corr[k]+corr[k+1]+1e-12)
        key=int(round(69+12*np.log2(sr/(k+shift)/440)))
        if not 21<=key<=106:continue
        if notes and notes[-1][2]==key and pos-notes[-1][1]<=hop:
            notes[-1][1]=pos+hop
        else:notes.append([pos,pos+hop,key])
    result=[]
    for l,r,key in notes:
        if r-l<3*hop:continue
        u=tm.beat(tm.sec(a)+l/sr);v=min(b,tm.beat(tm.sec(a)+r/sr))
        if v>u:result.append([u,v-u,key,85,0])
    return result
