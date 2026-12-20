"""Native mixer bindings, insert routing, and MIDI transport. Frame counts refer to stereo pairs."""
from equipment import *
from scipy import signal
import functools
I=ctypes.c_int
R=ctypes.c_float
D=ctypes.c_double
P=ctypes.c_void_p
A=np.ctypeslib.ndpointer(dtype=np.float32,ndim=2,flags=('C_CONTIGUOUS','WRITEABLE'))
MONO=np.ctypeslib.ndpointer(dtype=np.float32,ndim=1,flags=('C_CONTIGUOUS','WRITEABLE'))
native=ctypes.CDLL(str(APP/'native/fugavia.dll'))
def bind(f,out,*args):
    f.restype=out;f.argtypes=args
bind(native.fv_abi,I)
must(native.fv_abi()==3,'Native DSP ABI')
bind(native.fv_master,None,A,I,R)
bind(native.fv_sum,R,A,A,I)
bind(native.fv_gain,None,A,I,R,R,R)
bind(native.fv_pan,None,A,I,R,R)
bind(native.fv_voice,None,MONO,I,P,I,D,D,D,D,I,D,D,I,I,I)
bind(native.fv_make,P,I,R,R,R,R,R)
bind(native.fv_free,None,P)
bind(native.fv_fx,None,P,A,I)
def voice(count,y,step,key,offset,duration,kind,att,rel,first=0,last=0,xf=0):
    dst=np.empty(count,'f')
    if y is not None:y=np.ascontiguousarray(y,dtype='f').reshape(-1)
    native.fv_voice(dst,count,None if y is None else y.ctypes.data,0 if y is None else len(y),step,440*2**((key-69)/12),offset,duration,kind,att,rel,first,last,xf)
    return dst
@functools.lru_cache(maxsize=24)
def sample_file(path,sha,mtime,size,factory=False):
    f=local(path)
    must(digest(f)==sha,'音源が変更されています。機材を再登録してください')
    check_audio(f)
    y,sr=sf.read(f,dtype='float32',always_2d=True)
    must(np.isfinite(y).all(),'サンプルの数値が不正です')
    if factory:
        y=y[:int(6.5*sr)]
        amp=np.max(abs(y),axis=1)
        peak=max(1e-5,float(amp.max()))
        idx=np.flatnonzero(amp>peak*.022)
        y=y[max(0,int(idx[0] if len(idx)else 0)-int(sr*.004)):]
        y*=.94/peak
        y[-min(len(y),4096):]*=np.linspace(1,0,min(len(y),4096))[:,None]
    return tuple(np.ascontiguousarray(c) for c in y.T),sr
def sample_voice(d,params,k,vel,n,offset,duration,take=0,stereo=False):
    if d['format']=='sample':
        r={**d,'root':params.get('root',60),'start':0,'end':-1}
    else:
        switch=params.get('_switch',d.get('defaultSwitch'))
        if str(k) in d.get('switches',{}):
            return np.zeros((n,2) if stereo else n,'f')
        groups=d.setdefault('_keys',{})
        if k not in groups:groups[k]=[r for r in d['regions'] if r['lo']<=k<=r['hi']]
        r=next((r for r in groups[k] if r.get('switch',switch)==switch and r['lv']<=vel<=r['hv']
                and take%r.get('seq',1)==r.get('pos',1)-1),None)
        if not r:return np.zeros((n,2) if stereo else n,'f')
    st=Path(r['path']).stat()
    y,sr=sample_file(r['path'],r['sha'],st.st_mtime_ns,st.st_size,d.get('factory',False))
    a,b=r['start'],r['end'] or len(y)
    def sound(c):
        return voice(n,c,sr/F*2**((k-r['root'])/12),k,offset,duration,0,
                     r.get('ampeg_attack',.0015),r.get('ampeg_release',.2),a,b,0)*10**(r.get('volume',0)/20)
    left=sound(y[0])
    right=sound(y[-1]) if len(y)>1 else left
    if stereo:return np.column_stack((left,right))
    return (left+right)*.5
def bpm(tm,start):
    return 60/tm.r[max(0,bisect.bisect_right(tm.s,start/F)-1)]
class Instrument:
    def __init__(self,d,t,tm):
        self.worker=None;self.d=d;self.tm=tm;self.next=None;self.params=t.get('voiceParams',{})
        self.events=[];self.spans=[];self.cc={}
        for b,length,key,v,ch in t['notes']:
            a=round(tm.sec(b)*F);end=max(a+1,round(tm.sec(b+length)*F))
            self.events.extend([(a,1,int(key),int(v)),(end,0,int(key),0)])
            self.spans.append((a,end,int(key),int(v)))
        for cc,pts in t.get('cc',{}).items():
            self.cc[cc]=[(round(tm.sec(b)*F),int(v))for b,v in pts]
            self.events.extend((a,2,int(cc),v)for a,v in self.cc[cc])
        self.events.sort()
    def process(self,start,x):
        n=len(x);events=[]
        if start!=self.next:
            self.close()
            self.worker=Worker(self.d)
            if start:
                for cc,pts in self.cc.items():
                    j=bisect.bisect_left(pts,(start,))
                    if j:events.append((0,2,int(cc),pts[j-1][1]))
                events.extend((0,1,k,v)for a,b,k,v in self.spans if a<start<b)
        i=bisect.bisect_left(self.events,(start,));j=bisect.bisect_left(self.events,(start+n,))
        events.extend((a-start,kind,k,v)for a,kind,k,v in self.events[i:j])
        y=self.worker.process(x,start,bpm(self.tm,start),self.params,events)
        self.next=start+n
        return y
    def close(self):
        if self.worker:self.worker.close();self.worker=None
        self.next=None
def graphic(values):
    # Constant-Q peaking sections in a cascade, evaluated by native SciPy SOS.
    sections=[]
    for i,hz in enumerate(CENTRES):
        gain=values.get('band'+str(i),0)
        if not gain:continue
        w=2*math.pi*hz/F
        a=10**(gain/40)
        alpha=math.sin(w)/(2*4.)
        b=-2*math.cos(w)
        sections.append(np.array([1+alpha*a,b,1-alpha*a,1+alpha/a,b,1-alpha/a])/(1+alpha/a))
    return np.array(sections or [[1.,0.,0.,1.,0.,0.]])


def modal(values):
    """Stereo peaking filters for the hum, prime, nominal and dissonant bell modes."""
    root=values['root'];amp=values['weight'];focus=values['focus'];cut=values['beating']
    sections=[]
    for ratio,q,gain in ((.5,3.,.67*amp),(1.,9.,amp),(1.19,17.,-cut),
                          (1.5,10.,focus*.32),(2.,8.,focus),(2.52,17.,-cut*.81),
                          (2.675,19.,-cut*.51),(3.,8.,focus*.6),(3.27,16.,-cut*.59),
                          (3.87,21.,-cut*.48),(4.093,20.,-cut*.36),(6.,5.,focus*.38),
                          (10.66,6.,-cut*.29)):
        if gain==0 or ratio*root>=.47*F:continue
        w=2*math.pi*ratio*root/F
        a=10**(gain/40)
        alpha=math.sin(w)/(2*q)
        b=-2*math.cos(w)
        sections.append(np.array([1+alpha*a,b,1-alpha*a,1+alpha/a,b,1-alpha/a])/(1+alpha/a))
    return np.array(sections or [[1.,0.,0.,1.,0.,0.]])

def strike_curve(buf,at,hits,params):
    # Score-triggered shaping, independent of callback size and seek position.
    if not len(hits) or (not params['strike'] and not params['bloom']):return
    frames=np.arange(at,at+len(buf))
    idx=np.searchsorted(hits,frames,side='right')-1
    # Before the first hit there is no preceding event. Never read hits[-1].
    t=(frames-hits[np.maximum(idx,0)])/F
    attack=np.interp(t,[0,.012,.085,.36],[0,1,.94,0])
    body=np.interp(t,[0,.17,.51],[0,0,1])
    db=attack*params['strike']+body*params['bloom']
    buf*=np.where(idx>=0,10**(.05*db),1)[:,None]

class Stage:
    handle=worker=None
    def __init__(self,d,params):
        self.meta=d
        self.params=values(d,params);f=d['format']
        if f=='mixer':
            from desktop.mix_bus import processor
            self.dsp=processor(d['op'],self.params)
        elif f=='native' and d['op'] in (8,9):
            self.sos=(graphic if d['op']==8 else modal)(self.params)
            self.state=np.zeros((len(self.sos),2,2))
        elif f=='native':
            self.handle=native.fv_make(d['op'],*(list(self.params.values())+[0]*5)[:5])
            must(self.handle,'DSP を初期化できません')
        elif f=='ir':
            p=local(d['path']);must(digest(p)==d['sha'],'IRが変更されました。再登録してください')
            check_audio(p,True)
            ir,sr=sf.read(p,dtype='float32',always_2d=True)
            if sr!=F:ir=signal.resample(ir,max(1,round(len(ir)*F/sr)),axis=0)
            if ir.shape[1]==1:ir=np.repeat(ir,2,axis=1)
            self.ir=ir/max(float(np.linalg.norm(ir,axis=0).max()),1e-6)
            self.tail=np.zeros((len(ir)-1,2),'f')
        else:
            self.params=params
            self.worker=Worker(d)
    def run(self,x,start,tempo):
        if hasattr(self,'dsp'):self.dsp(x,start)
        elif hasattr(self,'sos'):
            if np.any(x) or np.any(self.state):
                x[:],self.state=signal.sosfilt(self.sos,x,axis=0,zi=self.state)
                self.state[np.abs(self.state)<1.e-22]=0
        elif self.handle:native.fv_fx(self.handle,x,len(x))
        elif self.worker:x[:]=self.worker.process(x,start,tempo,self.params)
        else:
            wet=signal.oaconvolve(x,self.ir,axes=0)
            wet[:len(self.tail)]+=self.tail
            self.tail=wet[len(x):].copy()
            x+=(wet[:len(x)]-x)*(self.params['mix']*.01)
    def close(self):
        if self.handle:native.fv_free(self.handle);self.handle=None
        if self.worker:self.worker.close();self.worker=None
    def __del__(self):self.close()
class Rack:
    def __init__(self,row,tm,db):
        self.tm=tm;self.slots=[];self.next=None;self.stages={};self.tail=0
        slots=row.get('fx',[])
        if any(s.get('device')=='modal_eq' for s in slots):
            self.hits=np.array(sorted({round(tm.sec(n[0])*F) for n in row.get('notes',[])}),dtype='i8')
        if any(row.get('eq',[])):slots=[dict(device='eq',params=dict(zip(('low','mid','high'),row['eq']))),*slots]
        for slot in slots:
            if slot.get('bypass'):continue
            key=slot['device'];d=db.get(key)
            must(d,'未登録のFXです。機材を再登録するかバイパスしてください')
            if d['format']=='mixer' and d['op'] in ('section_send','section_bus','room_bus','mastering'):continue
            if key=='tower':self.tail+=slot.get('params',{}).get('decay',8.7)+.3
            if key=='power_amp':self.tail+=.17
            window=tuple(round(tm.sec(b)*F)for b in slot['range']) if slot.get('range') else None
            params=slot.get('params',{})
            self.slots.append((d,params,window))
            if not window:
                if key=='hall':self.tail+=params.get('decay',2.4)+.25
                elif key=='delay':
                    fb=max(.01,params.get('feedback',34)/100)
                    self.tail+=min(18,params.get('time',335)*.001*math.ceil(math.log(.001)/math.log(fb)))
                elif d['format']=='ir':self.tail+=sf.info(d['path']).duration
                elif d['format'] in EXTERNAL:self.tail+=2
    def close(self):
        for s in self.stages.values():s.close()
        self.stages.clear();self.next=None
    def apply(self,x,start):
        must(x.ndim==2 and x.shape[1]==2 and x.flags.c_contiguous)
        if self.next!=start:self.close()
        for j,(d,params,window) in enumerate(self.slots):
            a,b=(max(start,window[0]),min(start+len(x),window[1])) if window else (start,start+len(x))
            if a>=b:continue
            if j not in self.stages:self.stages[j]=Stage(d,params)
            buf=x[a-start:b-start]
            if window:dry=buf.copy()
            self.stages[j].run(buf,a,bpm(self.tm,a))
            if d.get('op')==9 and d.get('format')=='native':strike_curve(buf,a,self.hits,self.stages[j].params)
            if window:
                p=np.arange(a,b)
                mix=np.clip(np.minimum(p-window[0],window[1]-p)/min(.008*F,max(1,(window[1]-window[0])/3)),0,1)
                buf[:]=dry+(buf-dry)*mix[:,None]
        self.next=start+len(x)
        return x
