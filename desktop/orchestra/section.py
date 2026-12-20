"""Distinct short takes, connected bows, a graded grand and choral sections."""
from . import stage as st, backline as back, nave
from .stage import F, sf, key, functools, json, np, BASE
from scipy import signal as sig
from scipy.ndimage import map_coordinates
from types import SimpleNamespace as O
import hashlib
from pathlib import Path
FS=F
bks={(r['pitch'],r['layer']):BASE/r['file'] for r in st.profiles.rows('grand')}
@functools.lru_cache(32)
def voice(pitch,layer):
 k=min((n for n,h in bks if h==2),key=lambda n:(abs(n-pitch),n))
 layer=layer if (k,layer)in bks else 2
 o,rate=sf.read(bks[k,layer],frames=FS*6)
 assert rate==FS
 # Preserve some width while stabilizing the center of the keyboard between samples.
 c=o.mean(1)
 s=(o[:,0]-o[:,1])*.5
 s=s*.39*c[:17520].std()/s[:17520].std()
 a=np.column_stack((c+s,c-s))
 gain=.13/np.std(a[:15570])
 a=sig.sosfilt(sig.butter(2,6400,'lowpass',fs=FS,output='sos'),a,axis=0)
 # Compensate for upper-register brightness and sampled piano tuning drift in cents.
 gain*=10**((-1.35 if pitch==74 else -.75 if pitch in {72,73} else .7 if pitch>=78 else 0)/20)
 a*=gain
 offset={48:-2,52:-2,56:-4,60:-1,64:-2,68:-2,72:-6.6,76:-4.4,80:.35}.get(k,0)
 ratio=2**((pitch-k-offset/100)/12)
 t=np.arange(0,len(a)-5,ratio)
 return np.column_stack([map_coordinates(ch,[t],order=3)for ch in a.T])

shorts={}
for ins in ('horn','trp'):
    entries=[(r['root'],r['layer'],BASE/r['file']) for r in st.profiles.rows(ins) if r['articulation']=='hit']
    if entries:shorts[ins]=entries
@functools.lru_cache(80)
def shortfile(file):
 y,f=sf.read(file,dtype='float32',always_2d=True);assert f==F
 y=st.filt(y,80,13500)
 env=np.mean(y[:len(y)//220*220].reshape(-1,220*y.shape[1])**2,axis=1)**.5
 ix=int(np.argmax(env>.32*env.max()));j=max(0,ix-9)
 y=y[220*j:];y=y/(st.rms(y[:int(F*.152)])+1e-7)
 return y,(ix-j)*220/F
def shift(x,r):
 t=np.arange(int((len(x)-2)/r),dtype='f')*r
 ix=t.astype(np.int32);f=t-ix.astype('f')
 if x.ndim==2:f=f[:,None]
 return x[ix]+(x[ix+1]-x[ix])*f
def sound(pl,ins,p,d,v,sty,id):
 if ins=='pno':
    length=round((d+(.98 if d>1.3 else .57))*F)
    src=voice(p,3 if v>1.10 and p<74 else 2)[:length].copy()
    tt=np.arange(len(src))/F
    src*=np.exp(-np.maximum(tt-d,0)/(.20 if d>1.3 else .107))[:,None]
    return src.astype('f'),0.
 if ins=='kick':
    y=back.shell('kick',id%4)[:,0].copy()
    t=np.arange(len(y),dtype='f')/F
    y+=.74*np.sin(2*np.pi*(54*t+1.32*(1-np.exp(-78*t))+.36*(1-np.exp(-574*t))))*np.exp(-14.2*t)
    y+=.18*st.filt(y,1650,5200)
    return y,0
 if ins=='sn':
    return back.shell('sn',id%4),0.
 if ins in ('hi','alt'):
    t=np.linspace(0,1,44)
    dyn=67+v*11+pl.r.uniform(-10,8)+25*np.sin(t*np.pi)-11*t**5
    return nave.voice(pl,O(inst=ins,nn=p,style=sty),d,dyn,True,sty)
 if ins in shorts and sty=='hit':
    vel=3 if v>.84 or id%3==0 else 2
    opts=shorts[ins]
    cost=lambda e:abs(e[0]-p)+.65*abs(e[1]-vel)
    mn=min(map(cost,opts));pat=[a for a in opts if cost(a)==mn]
    root,dyn,path=pat[id%len(pat)]
    a,anchor=shortfile(path);r=2**((p-root)/12)
    l=min(len(a),round(r*F*(d+anchor/r+min(.126,d*.89))))
    y=st.startend(a[:l].copy(),.0003,min(l/F*.36,.092))
    return shift(y,r) if r!=1 else y,anchor/r
 original=ins
 if sty=='hit':ins={'vln':'vshort','vc':'cshort','viola':'ashort','bone':'stbr'}.get(ins,ins)
 if sty=='trem':ins={'vln':'vt','vc':'ct','viola':'atrem'}.get(ins,ins)
 if not st.bank.get(ins):ins=original
 art='lead'
 if ins in st.sus:
    if sty=='hit':art='marc'
    elif sty in ('swell','trem') and d>.72:art='pad'
    elif d<.314 or sty=='link':art='legato'
    elif d<.56 and ins in ('bone','trp','tb','bass'):art='legato'
 if ins in ('hat','open','snlo','tom','frame','bd','gong','crash'):d=min(2.6,d)
 return pl.note(O(inst=ins,nn=p,vol=v,style=art),d)

def bow(pl,ins,n,d,v,slurred,connected,section,seatno):
    # Use a different stretch of a recorded section for each connected bow.
    # Adjacent note bodies share a short equal-power crossfade centered on the change.
    # Alternate desk layers around normal velocity to avoid phase-locked double stops.
    soft=v<.93 or section in ('inside','line','high')
    if ins=='vln':
        layer=0 if soft or seatno%2 else 1
    elif ins=='vc':layer=int(v>.94)
    else:layer=1
    bank=st.bank[ins]
    ix=min(range(len(bank)),key=lambda j:abs(n-bank[j][0])+abs(bank[j][1]-layer)*2.8)
    note,dyn,_,c,_=bank[ix]
    src,rate,lag=st.raw(ins,ix)
    ratio=rate/F*2**((n-note-c*.009)/12)
    vinc=ins in ('vln','viola')
    fadein=min(.058,d*.23) if slurred else min(.063,d*.28)
    out=min(.055,d*.27) if connected else min(.185,d*.44)
    length=round((fadein+d+out)*F)
    r=pl.r
    if slurred:
        # Four offsets separate the bow noise of neighbouring players in the same sample.
        start=r.uniform(.53,1.12)+(seatno%4)*.37
    else:
        start=r.uniform(.023,.06)
    start=max(.0,min(start,len(src)/rate-.25-length/F*ratio))
    if start<.02 and slurred:start=.22
    p0=round(start*rate)
    if p0+length*ratio>=len(src)-2:p0=0
    if length*ratio+p0>=len(src)-2:src=st.extend(src,int(length*ratio+p0)+5)
    t=np.arange(length,dtype='f')/F-fadein
    u=np.arange(length,dtype='f')*ratio+p0
    j=u.astype('i');u-=j
    # Opposite seats use different microphone channels before the DAW places them.
    ch=seatno%2
    y=src[j,ch]+(src[j+1,ch]-src[j,ch])*u
    # Keep natural bow motion and compensate for irregular recording levels slowly.
    rms=st.rms(y)
    y/=max(.14,rms)
    local=np.interp(np.arange(length),np.arange(0,length,256),np.sqrt(st.uniform_filter1d(y*y,6001)[::256].clip(.02))).astype('f')
    y*=np.clip(local**(-.47),.66,1.63)
    a=np.clip((t+fadein)/(2*fadein),0,1)
    b=np.clip((d+out-t)/((2. if connected else 1.43)*out),0,1)
    amp=np.sin(1.570796*a)*np.sin(1.570796*b)
    amp*=.927+.084*np.sin(3.141592*np.clip(t/d,.0,1))
    if not slurred and not vinc:amp*=1.08
    return y*amp,fadein