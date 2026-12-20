"""Dry section singers."""
from .stage import *
choirs={}
for key_name in ('hi','lo','alt','ten'):
 if key_name in profiles.available():
    for r in profiles.rows(key_name):
        choirs.setdefault((r['part'],r['articulation'],r['layer']),{})[r['pitch']]=BASE/r['file']
@functools.lru_cache(108)
def source(path,part):
    # Standard PCM only. Parsing and hash checks take place during acquisition.
    y=np.fromfile(path,dtype='<i2',offset=44).reshape(-1,2).astype('f')/32768
    y=filt(y,91 if part in 'AS' else 53,10700)
    env=np.mean(y[:len(y)//441*441].reshape(-1,882)**2,axis=1)**.5
    body=np.median(env[88:480])
    # The source onsets include individual breaths. Locate the body, not the first nonzero sample.
    k=np.argmax(uniform_filter1d(env,8)>body*.69)*441
    return y/max(body,.001),k
def take(part,v,layer,n,length,delay,start,dt,body):
    opts=choirs[(part,v,layer)]
    tone=min(opts,key=lambda t:abs(t-n))
    y,anchor=source(opts[tone],part)
    rate=2**((n-tone+dt(-.026,.026))/12)
    base=anchor+int(start*F) if body else anchor
    offset=max(0,base-int(delay*rate*F))
    need=int(rate*length+offset)+4
    if need>len(y)*.84:y=extend(y[:int(len(y)*.78)],need+3)
    t=f32(length)*rate+offset
    idx=t.astype('i');a=(t-idx.astype('f'))[:,None]
    return y[idx]*(1-a)+y[idx+1]*a
def voice(player,e,d,dyn,legato,vowel):
    part=dict(hi='S',alt='A',ten='T',lo='B')[e.inst]
    n=e.nn
    # Switch near vocal register boundaries to limit formant shift when transposing vowels.
    if part=='B' and n>65:part='T'
    if part=='T' and n>70:part='A'
    if part=='A' and n<54:part='T'
    if part=='S' and n<58:part='A'
    # Stay in the requested section if an adjacent vocal register was not installed.
    if not any(p==part for p,_,_ in choirs):part=dict(hi='S',alt='A',ten='T',lo='B')[e.inst]
    dt=player.r.uniform
    fast=d<.53 or e.style=='chant'
    delay=min(.089 if fast or legato else .182,.32*d)
    tail=min(.31 if not fast else .116,d*.47)
    length=int((d+delay+tail)*F)
    body=fast or legato
    start=dt(.39,2.58)
    fd=float(np.mean(dyn))
    # The two adjacent recorded dynamic layers share one power envelope across a vowel.
    a,b,index=('p','mf',0) if fd<70 else ('mf','f',1)
    left=take(part,vowel,a,n,length,delay,start,dt,body)
    right=take(part,vowel,b,n,length,delay,start,dt,body)
    cross=np.interp(np.linspace(0,1,length),np.linspace(0,1,len(dyn)),dyn).astype('f')
    ratio=np.clip((cross-12)/58 if index==0 else (cross-70)/53,0,1)[:,None]
    y=left*np.sqrt(1-ratio)+right*np.sqrt(ratio)
    gain=rms(y[int(delay*F):int((d+delay)*F)])
    y*=np.clip(1/max(.08,gain),.57,1.9)
    if body:
        y*=shape(length,[0,delay*.4,delay+.017,delay+d*.44,delay+d,delay+d+tail],[.0,.26 if not legato else .51,1.08,.99,.87,.0])
    else:
        y*=shape(length,[0,delay,d*.6+delay,d+delay,d+delay+tail],[.51,1,1.03,.87,.08])
    if vowel in ['eh','ee']:y*=.88
    return startend(y,min(delay*.79,.065),tail),delay