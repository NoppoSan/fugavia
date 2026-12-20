"""Independent track inserts, post-fader sends, stereo returns and section buses."""
import math, functools
from collections import defaultdict
from library import F, np, must, APP
from scipy import signal, fft
from .live_voice import Voice as LiveVoice, ROOT

def db(x):return 10**(x/20)
def catalog(p):
    items={}
    def add(k,name,scope,*args):
        items[k]=dict(name=name,kind='fx',format='mixer',vendor='Fugavia',op=k,scope=scope,params=args)
    def pct(key,name,x=100,top=150):return p(key,name,0,top,x,1,'%')
    def gain(key,name,x=0):return p(key,name,-72,12,x,.1,'dB')
    def width():return pct('width','ステレオ幅',100,200)
    group=p('group','セクション番号',1,12,1)
    # Zero disables the position. 1–123 select stable stereo reflection paths, not track numbers.
    add('section_send','セクションとホール送り','track',group,
        p('left','左の座席',0,123,0),p('right','右の座席',0,123,0),pct('early','座席の反射',0),
        pct('send','ホール送り',23),width())
    add('section_bus','セクション・フェーダー','master',group,gain('gain','音量'),p('pan','パン',-1,1,0,.01),
        width(),pct('send','残響の倍率'),pct('early','反射の倍率'),p('mute','ミュート',0,1,0))
    add('room_bus','ホール・リターン','master',p('profile','1石造 2拡散 3演奏会場',1,3,1),
        p('decay','残響時間',.4,9,3.35,.01,'s'),p('pre','追加の初期遅延',0,180,0,1,'ms'),
        p('damp','高域の上限',600,17000,11500,50,'Hz'),pct('late','残響',100,200),
        pct('early','客席反射',100,200),width())
    add('mastering','マスター・先読みリミッター','master',gain('trim','入力の補正'),
        p('reference','基準レベル',-40,0,-16,.1,'dB'),p('glue','平均音量の圧縮',0,30,16,.1,'%'),
        p('window','平均時間',40,600,320,2,'ms'),p('peak','ピーク検出',5,160,71,1,'ms'),
        p('smooth','変化の平滑化',2,110,54,1,'ms'),p('ceiling','出力の上限',-18,-.1,-1.65,.05,'dB'),
        p('scoreTail','譜面の終止位置を使う',0,1,1),p('fadeOut','終止フェード',0,8,1.27,.01,'s'))
    add('bass_focus','低域の定位','both',p('freq','中央に寄せる帯域',40,280,100,1,'Hz'),pct('center','中央に寄せる量',60,100))
    add('tower','鐘楼の反射','both',p('decay','残響時間',.5,10,8.7,.05,'s'),
        pct('mix','反射音',48),pct('cross','左右の回り込み',28,80),p('pre','追加遅延',0,160,0,1,'ms'))
    add('power_amp','ギターアンプ・キャビネット','both',p('drive','入力ゲイン',.05,4,1.57,.01),
        p('cabL','左キャビネット',0,14,11),p('cabR','右キャビネット',0,14,13),
        gain('output','出力',-4),pct('mix','ウェット',100,100))
    add('bass_amp','ベースアンプ','both',p('drive','入力ゲイン',.05,4,1,.01),gain('output','出力',0),pct('mix','ウェット',100,100))
    add('desk_eq','4バンド・パラメトリックEQ','both',
        *(v for i,h in enumerate((110,360,1630,5200),1) for v in (
        p('hz'+str(i),str(i)+' 周波数',20,19900,h,1,'Hz'),p('q'+str(i),str(i)+' Q',.1,8,.85,.01),
        p('db'+str(i),str(i)+' 増減',-18,18,0,.01,'dB'))))
    return items

def validate(row,master):
    seen=set()
    for s in row.get('fx',[]):
        k=s.get('device')
        if k not in ('section_send','section_bus','room_bus','mastering'):continue
        must((k!='section_send')==master and not s.get('range'),'セクションと残響は対応するラックの全体に追加してください')
        key=(k,round(s.get('params',{}).get('group',1)) if k=='section_bus' else 0)
        if not s.get('bypass'):
            must(key not in seen,'同じ送り先のバスがすでにあります')
            seen.add(key)

def curve(row,tm):
    pts=row.get('faderCurve',[])
    if not pts:return None
    x=np.array([tm.sec(b)*F for b,v in pts]);levels=np.array([v for b,v in pts])
    def apply(y,start):
        if np.any(y):
            y*=np.power(10.,np.interp(np.arange(start,start+len(y)),x,levels)/20).astype('f')[:,None]
    return apply

def band(lo,hi,fs=F):return signal.butter(2,(lo,hi),fs=fs,btype='band',output='sos')
def cut(hz,kind='lowpass',order=2,fs=F):return signal.butter(order,hz,fs=fs,btype=kind,output='sos')
def peak(f,q,g,fs=F):
    a=10**(g/40);w=2*math.pi*f/fs;al=math.sin(w)/(2*q)
    return np.array([[1+al*a,-2*math.cos(w),1-al*a,1+al/a,-2*math.cos(w),1-al/a]])/(1+al/a)

class Filter:
    def __init__(self,*sos):
        self.sos=np.vstack(sos).astype('f')
        self.state=np.zeros((len(self.sos),2,2),'f')
    def __call__(self,x):
        if not np.any(x) and not np.any(self.state):return x
        y,self.state=signal.sosfilt(self.sos,x,axis=0,zi=self.state)
        self.state[np.abs(self.state)<1e-22]=0
        y[np.abs(y)<1e-22]=0
        return y

class Convolve:
    """Nonuniform partitions. The later field runs at a longer hop with the same arrival time."""
    def __init__(self,ir,hop=1024):
        self.parts=[]
        while len(ir)>8*hop:
            self.parts.append(_Partition(ir[:3*hop],hop))
            ir=ir[3*hop:]
            hop*=4
        self.parts.append(_Partition(ir,hop))
    def __call__(self,x):
        y=self.parts[0](x)
        for part in self.parts[1:]:y+=part(x)
        return y

class _Partition:
    """Causal stereo partitioned convolution. Fixed hop independent of hardware buffer size."""
    def __init__(self,ir,hop=1024):
        self.h=hop;self.pos=0
        self.pending=np.zeros((hop,2),'f')
        self.out=np.zeros_like(self.pending);self.tail=self.out.copy()
        m=math.ceil(len(ir)/hop)
        padded=np.pad(ir,((0,m*hop-len(ir)),(0,0))).astype('f')
        self.freq=fft.rfft(padded.reshape(m,hop,2),2*hop,axis=1)
        self.queue=np.zeros_like(self.freq)
        self.idx=0;self.remain=0
    def __call__(self,x):
        if not self.remain and not np.any(self.out) and not np.any(self.pending) and not np.any(x):
            self.pos=(self.pos+len(x))%self.h
            return np.zeros_like(x)
        h=self.h;output=np.empty_like(x)
        j=0
        while j<len(x):
            n=min(h-self.pos,len(x)-j)
            self.pending[self.pos:self.pos+n]=x[j:j+n]
            output[j:j+n]=self.out[self.pos:self.pos+n]
            j+=n;self.pos+=n
            if self.pos<h:continue
            self.pos=0
            i=self.idx;m=len(self.freq)
            if np.any(self.pending):
                spec=fft.rfft(self.pending,2*h,axis=0)
                self.queue[i:]+=self.freq[:m-i]*spec
                if i:self.queue[:i]+=self.freq[m-i:]*spec
                self.remain=m+1
            if self.remain:
                y=fft.irfft(self.queue[i],axis=0)
                self.out[:]=y[:h]+self.tail;self.tail[:]=y[h:]
                self.queue[i].fill(0);self.remain-=1
            else:self.out.fill(0)
            self.idx=(i+1)%m
            self.pending.fill(0)
        return output

def width(y,w):
    if w!=100:
        mid=y.mean(axis=1)
        y-=mid[:,None];y*=w*.01;y+=mid[:,None]
def unit(x):return x/max(np.sqrt(np.sum(x*x)),1e-8)
def filt(x,lo,hi):return signal.sosfilt(band(lo,hi).astype('f'),x,axis=0)
def offset(ir,ms):return np.pad(ir,((round(ms*F/1000),0),(0,0)))

@functools.lru_cache(16)
def diffuse(profile,decay,damp,pre):
    rng=np.random.default_rng((0,3314,8827,601)[profile])
    size=round(decay*F);t=np.arange(size,dtype='f')/F
    a=np.zeros((size,2),'f')
    shared=rng.standard_normal(size,dtype='f')
    layers={1:[(90,405,1.13,.68),(405,1770,1,.77),(1770,5290,.74,.45),(5290,13200,.52,.16)],
            2:[(130,430,.86,.54),(430,1840,.916,1.),(1840,5600,.709,.85),(5600,11000,.50,.32)],
            3:[(110,1800,1,1.),(1800,6600,.76,.64),(6610,12500,.53,.21)]}[profile]
    for ch in range(2):
        for j,(low,high,length,gain) in enumerate(layers):
            noise=rng.standard_normal(size,dtype='f')
            if j==0 and profile==1:noise=.57*noise+.68*shared
            mix=filt(noise,low,high)
            mix*=np.exp(-6.908*t/(decay*length))
            mix*=np.clip((t-.076)/.16,0,1)**1.25 if profile==2 else np.sin(np.clip((t-.038)/.099,0,1)*1.5708)**2
            a[:,ch]+=unit(mix)*(gain*.71)
        if profile!=2:
            for ms,vol in [(19,.21),(29,-.18),(38,.19),(42,-.14),(63,.16),(78,.11),(93,-.08),(121,.11),(177,.074)]:
                a[round((ms+rng.uniform(-2.5,2.5))*F*.001),ch]+=vol
    return offset(filt(a,113,min(damp,18000)),pre)

@functools.lru_cache(8)
def tower(decay,pre):
    r=np.random.default_rng(1566)
    m=round((decay+.3)*F);u=np.arange(m,dtype='f')/F
    a=np.zeros((m,2),'f')
    for j in range(2):
        for bottom,top,seconds,amt in [(45,165,8.7,.55),(165,690,7.73,.59),(690,3700,5.1,.39)]:
            room=filt(r.standard_normal(m,dtype='f'),bottom,top)
            room*=(1-np.exp(-u*11))*np.exp(-6.907*u/(seconds*decay/8.7))
            a[:,j]+=amt*unit(room)
        for h,v in [(.044,.22),(.088,.17),(.119,-.24),(.156,.19),(.231,.13),(.312,-.12),(.461,.09)]:
            a[int((h+r.uniform(-.007,.007))*F),j]+=v
    return offset(a[1024:],pre)

@functools.lru_cache(160)
def reflection(i):
    from .orchestra import profiles
    room=profiles.aux('ir0-'+str(i));dry=profiles.aux('ir2-'+str(i))
    if not room or not dry:
        # Deterministic, band-limited early reflections for rooms without measured responses.
        rng=np.random.default_rng(i)
        a=np.zeros((F//6,2),'f')
        for ch in range(2):
            pos=rng.integers(F//65,len(a),size=24)
            a[pos,ch]=rng.uniform(-1,1,24)*np.exp(-pos/(F*.06))
        return filt(a,82,9900)
    a=np.fromfile(room,'<f4').reshape(2,-1)
    direct=np.fromfile(dry,'<f4').reshape(2,-1)
    a[:,:direct.shape[1]]-=direct
    near=round(np.argmax(abs(direct),axis=1).mean())
    a=a[:,near:].T.copy()
    a*=np.interp(np.arange(len(a))/F,[0,.008,.034,.09,.15,1.25,2.48],[0,.61,.91,.95,1,1.17,.04])[:,None]
    a=filt(a,82,9900)
    return a/max(float(np.linalg.norm(a,axis=0).mean()),1e-7)

def amp(p):
    from .orchestra.pickup import speaker
    cab=Convolve(np.column_stack((speaker(round(p['cabL'])),speaker(round(p['cabR'])))),256)
    before=Filter(cut(71,'highpass'),peak(135,.7,-3.3),peak(840,.67,5.2),peak(2950,.76,3.),cut(8150))
    # Continuous oversampling with persistent filter states across device blocks.
    up=Filter(cut(17600,order=6,fs=3*F))
    hot=Filter(cut(125,'highpass',1,3*F),cut(5770,order=1,fs=3*F))
    hard=Filter(cut(67,'highpass',1,3*F),peak(830,.89,-2.6,3*F))
    down=Filter(cut(17700,order=7,fs=3*F))
    after=Filter(cut(82,'highpass',3),peak(125,.86,1.25),peak(304,1.24,-3.4),peak(718,.78,-3.7),
                 peak(1440,1.3,-1.9),peak(2350,.95,2.4),peak(4200,1.2,-1.1),cut(8200,order=3))
    def run(x,start):
        if not p['mix']:return
        y=np.zeros((len(x)*3,2),'f');y[::3]=3*before(x)
        y=hot(np.tanh(up(y)*(6.9*p['drive'])+.074)-np.float32(math.tanh(.074)))
        y=hard(np.tanh(y*3.22-.105)+np.float32(math.tanh(.105)))
        y=down(np.tanh(y*1.52))[::3]
        y=after(cab(y))*db(p['output'])*.1
        x+=(y-x)*(p['mix']*.01)
    return run

def processor(k,p):
    if k=='bass_focus':
        low=Filter(cut(p['freq']))
        def centre(x,start):
            y=low(x)
            side=(y[:,0]-y[:,1])*(p['center']*.005)
            x[:,0]-=side;x[:,1]+=side
        return centre
    if k=='power_amp':return amp(p)
    if k=='bass_amp':
        low=Filter(band(26,285));mid=Filter(band(245,1640));top=Filter(band(1090,4200));out=Filter(band(29,4150))
        def bass(x,start):
            a=x*(p['drive']*6)
            y=out(np.tanh(4.7*low(a))+.41*np.tanh(6.1*mid(a))+.17*top(a))
            x+=(y*(.113*db(p['output']))-x)*(p['mix']*.01)
        return bass
    if k=='desk_eq':
        eq=Filter(*(peak(p['hz'+s],p['q'+s],p['db'+s]) for s in '1234'))
        def apply(x,start):x[:]=eq(x)
        return apply
    if k=='tower':
        reverb=Convolve(tower(p['decay'],p['pre']))
        def room(x,start):
            if p['mix'] and np.size(x):
                a=p['cross']*.01
                x+=reverb(x*(1-a)+x[:,::-1]*a)*(.00225*p['mix'])
        return room
    raise ValueError('FXを確認してください')

class Console:
    def __init__(self,doc,strips,tm,dbase):
        from equipment import values
        def slots(t):
            for s in t.get('fx',[]):
                k=s['device']
                if k in ('section_send','section_bus','room_bus','mastering') and not s.get('bypass'):
                    yield k,values(dbase[k],s.get('params',{}))
        self.groups={};self.routes={};self.room=None
        self.level=curve(doc,tm);self.mastering=None
        for k,p in slots(doc):
            if k=='section_bus':self.groups[round(p['group'])]=p
            if k=='room_bus':self.room=p
            if k=='mastering':self.mastering=Mastering(p)
        for s in strips:
            for k,p in slots(s.track):
                if k=='section_send':self.routes[s]=p
        self.tail=0
        if self.room and self.routes:
            if self.room['late'] and any(p['send'] for p in self.routes.values()):
                self.tail=self.room['decay']+.03+self.room['pre']*.001
            if self.room['early'] and any(p['early'] for p in self.routes.values()):self.tail=max(2.55,self.tail)
        self.next=None
        self.close()
    def close(self):
        self.seats={};self.reverb=None;self.next=None
    def start(self,start,n):
        if self.next!=start:self.close()
        self.next=start+n
        self.inputs={}
        if self.routes and self.room:self.send=np.zeros((n,2),'f')
    def feed(self,strip,y,x):
        r=self.routes.get(strip)
        if r is None:return x
        i=round(r['group']);bus=self.groups.get(i)
        width(y,r['width'])
        if bus:
            if bus['mute']>=.5 or bus['gain']<=-72:
                y.fill(0);return x
            width(y,bus['width'])
            pan=bus['pan']
            y*=np.array([math.sqrt(1-pan),math.sqrt(1+pan)],'f')*db(bus['gain'])
        if not self.room:return x
        if self.room['late'] and r['send']:
            self.send+=y*(r['send']*(bus['send'] if bus else 100)*.0001)
        mix=r['early']*(bus['early'] if bus else 100)*.0001
        if mix and self.room['early']:
            l,h=round(r['left']),round(r['right'])
            mono=y.mean(1)
            for j,seat in enumerate((l,h)):
                if not seat or (j and h==l):continue
                if seat not in self.inputs:self.inputs[seat]=np.zeros(len(y),'f')
                self.inputs[seat]+=(mono if h==l else (mono*.38+y[:,j]*.62)*.7071)*mix
        return x
    def apply(self,x,start):
        p=self.room
        if p and self.routes:
            wet=np.zeros_like(x)
            if p['late'] and (self.reverb or np.any(self.send)):
                if not self.reverb:
                    self.reverb=Convolve(diffuse(round(p['profile']),p['decay'],p['damp'],p['pre']))
                wet+=self.reverb(self.send*.76+self.send[:,::-1]*.33)*(.01*p['late'])
            if self.inputs:
                if not self.seats:self.seats=SeatMatrix(self.inputs)
                wet+=self.seats.render(self.inputs)*(p['early']*.01)
            width(wet,p['width'])
            x+=wet
        if self.level:self.level(x,start)


class SeatMatrix:
    """Sum linear seat paths in frequency space before one inverse FFT per ear."""
    def __init__(self,seats):
        self.keys=sorted(seats)
        sources=[reflection(i) for i in self.keys]
        self.parts=[]
        start=0
        for hop in (2048,8192,32768):
            length=max(len(a) for a in sources)-start
            if length<=0:break
            end=start+(3*hop if hop<32768 else length)
            self.parts.append(MatrixPart([x[start:end] for x in sources],hop))
            start=end
    def render(self,inputs):
        x=np.stack([inputs[i] for i in self.keys])
        y=self.parts[0].run(x)
        for part in self.parts[1:]:y+=part.run(x)
        return y

class MatrixPart:
    def __init__(self,irs,hop):
        self.hop=h=hop;self.pos=0
        n=math.ceil(max(map(len,irs))/h)
        self.response=np.empty((len(irs),n,2,h+1),'complex64')
        for i,ir in enumerate(irs):
            block=np.zeros((2,n*h),'f')
            block[:,:len(ir)]=ir.T
            self.response[i]=fft.rfft(block.reshape(2,n,h),n=h*2,axis=2).transpose(1,0,2)
        self.pending=np.zeros((len(irs),h),'f')
        self.queue=np.zeros((n,2,h+1),'complex64')
        self.out=np.zeros((h,2),'f');self.tail=self.out.copy()
        self.alive=0
    def run(self,x):
        h=self.hop
        y=np.empty((x.shape[1],2),'f')
        j=0
        while j<len(y):
            n=min(h-self.pos,len(y)-j)
            self.pending[:,self.pos:self.pos+n]=x[:,j:j+n]
            y[j:j+n]=self.out[self.pos:self.pos+n]
            j+=n;self.pos+=n
            if self.pos<h:continue
            self.pos=0
            if np.any(self.pending):
                w=fft.rfft(self.pending,n=h*2,axis=1,workers=2)
                self.queue+=np.einsum('sf,spcf->pcf',w,self.response,optimize=False)
                self.alive=len(self.queue)+1
            if self.alive:
                z=fft.irfft(self.queue[0],axis=1).T
                self.out[:]=z[:h]+self.tail
                self.tail[:]=z[h:]
                self.queue[:-1]=self.queue[1:]
                self.queue[-1].fill(0)
                self.alive-=1
            else:self.out.fill(0)
        return y


class Mastering:
    """Centred RMS program gain and stereo-linked look-ahead limiting.
    The upstream timeline advances by the look-ahead once. Output stays at the requested beat.
    """
    def __init__(self,params):
        self.p=params;self.next=None
        self.window=round(params['window']*.0005*F)
        self.peak=round(params['peak']*.0005*F)
        self.smooth=round(params['smooth']*.0005*F)
        self.ahead=self.window+self.peak+self.smooth+4
    def render(self,fetch,at,n,gain):
        from scipy.ndimage import maximum_filter1d, uniform_filter1d
        h=self.ahead
        if self.next!=at:
            self.pad=np.zeros((h,2),'f')
            x,levels=fetch(at,n+h)
        else:x,levels=fetch(at+h,n)
        self.next=at+n
        a=np.vstack([self.pad,x])
        self.pad=a[n:].copy()
        # Work in floating point until the final ceiling, with no gain printed into a voice.
        a*=gain*db(self.p['trim'])
        energy=np.mean(a.astype('d')**2,axis=1)
        avg=uniform_filter1d(energy,self.window*2+1,mode='constant')
        ref=db(self.p['reference'])**2
        a*=(.78+np.maximum(0,avg)/ref)[:,None]**(-self.p['glue']*.01)
        envelope=maximum_filter1d(abs(a).max(1),self.peak*2+1)
        limit=np.minimum(1.,db(self.p['ceiling'])/(envelope+.0001))
        scale=uniform_filter1d(limit,2*self.smooth+1)
        if self.peak<self.smooth:scale=np.minimum(limit,scale)
        return np.ascontiguousarray(a[h:h+n]*scale[h:h+n,None]),levels
