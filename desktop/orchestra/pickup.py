"""Multi-sampled electric guitar into a pair of continuous high-gain amp and cabinet paths."""
import numpy as np, math, functools
import scipy.signal as dsp
from scipy.ndimage import uniform_filter1d
from .stage import F,raw,BASE,rms,filt,sf
from . import profiles
_RECORDS={(r['pitch'],r['alt']):r for r in profiles.rows('gtr')}
DI=sorted({k[0] for k in _RECORDS})
@functools.lru_cache(None)
def pickup(i,take):
    y,sr=sf.read(BASE/_RECORDS[DI[i],take]['file'],frames=5*48000,dtype='float32')
    assert sr==48000 and y.ndim==1
    off=max(0,np.argmax(abs(y[:sr])>.043*max(abs(y[:sr])))-round(.0011*sr))
    y=filt(y[off:],34,12900,sr)
    y*=.115/max(.005,rms(y[1800:9500]))
    return y
def note(nn,k,length,kind,cents):
    # Keep fifths on the adjacent string; use the thickest string for the root.
    i=min(range(len(DI)),key=lambda r:abs(nn-DI[r])+(.79 if r in (3,5) and kind==0 else 0))
    k=_RECORDS[DI[i],k]['substitute']
    x=pickup(i,k)
    incr=48000/F*2**((nn-DI[i]+(cents-_RECORDS[DI[i],k]['cents'])/100)/12)
    pos=np.arange(length,dtype='f')*incr
    if pos[-1]>len(x)-3:x=np.pad(x,(0,3+int(pos[-1])-len(x)))
    j=pos.astype(np.int32)
    return x[j]+(x[j+1]-x[j])*(pos-j.astype('f'))
def rolloff(x,cut,fs=F,kind='lowpass',order=2):
    return dsp.sosfilt(dsp.butter(order,cut,fs=fs,btype=kind,output='sos').astype('f'),x).astype('f')
def peak(x,f,q,db,fs=F):
    # A biquad with unity gain outside the band, to avoid parallel-filter phase buildup.
    a=10**(db/40); w=2*math.pi*f/fs; al=math.sin(w)/(2*q)
    b=[1+al*a,-2*math.cos(w),1-al*a];d=[1+al/a,-2*math.cos(w),1-al/a]
    return dsp.lfilter(np.array(b,'f'),np.array(d,'f'),x)
@functools.lru_cache(None)
def speaker(no):
    path=profiles.aux('cab'+str(no))
    if not path:
        # A short low-passed impulse substitutes for a missing cabinet, never a song sample.
        return dsp.firwin(127,5200,fs=F).astype('f')
    h,sr=sf.read(path,frames=6900,dtype='float32')
    assert sr==F and h.ndim==1
    h[3840:]*=np.linspace(1,0,len(h)-3840)**2
    return h/np.linalg.norm(h)
def di(nn,style,natural,space,j,velocity):
    mute=style not in ('open','open_single')
    sustain=min(natural+.026,space+.003) if not mute else min(.183,space*.96,natural*1.37+.018)
    rel=.039 if mute else (.042 if space-natural<.035 else .073)
    length=max(1200,round(F*(sustain+rel)))
    result=np.zeros((length+330,2),'f')
    for ch in range(2):
        r=np.random.default_rng(2207+ch*131+j).uniform
        # Different pick orders decorrelate the stereo pair without a fixed delay.
        take=[2,0,3,1,0,2,1,3] if ch else [0,3,1,2,3,1,2,0]
        u=np.arange(length,dtype='f')/F
        vel=(velocity**.92)*(1.07 if j%2==0 else .994)*r(.958,1.051)
        env=np.clip((sustain+rel-u)/rel,0,1)**1.88
        env*=np.minimum(1,u*1900)
        chord=np.zeros(length,'f')
        pick=(j%2==1 and mute and space<.21)
        nstrings=1 if style in ('tight','single','open_single') else 2 if mute else 3
        strum=r(.00155,.0038) if mute else r(.00235,.0044)
        for z in range(nstrings):
            wait=round((nstrings-1-z if pick else z)*strum*F)
            t=take[(j+z*3)%len(take)]
            cents=r(-1.8,1.8)+(-.97 if not ch else 1.21)
            a=note(nn+(0,7,12)[z],t,length-wait,z,cents)
            if mute:
                # The palm arrests the upper string modes before the fundamental.
                low=rolloff(a,465)
                u0=u[:len(a)]
                a=low*np.exp(-u0*(10.7+z*5.3))+(a-low)*np.exp(-u0*(23+z*6.5))
            chord[wait:]+=a*(1.,.78 if not mute else .49,.46)[z]
        if mute:chord*=1.57
        y=chord*env*vel
        at=round(F*(.0048+r(-.001,.001))) if ch else 0
        result[at:at+length,ch]=y
    return result,.001