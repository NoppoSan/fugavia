"""A hanging bourdon. Decay is independent of key-off; onset is the clapper contact."""
from . import stage as st
from .stage import F,raw,f32,shape,stereo,filt,rms,startend
import numpy as np, math,functools
import scipy.signal as dsp
def layer(ins,ix,n,rate):
    w,sr,_=raw(ins,ix)
    w=w[int(np.argmax(abs(w).mean(1)>.064)):]
    xx=f32(n)*(sr/F*rate)
    a=np.stack([np.interp(xx,np.arange(len(w)),v,right=0) for v in w.T],1).astype('f')
    return a/max(.0001,rms(a[:F//5]))
@functools.lru_cache(1)
def _kernel():
    # Allow older DSP builds to keep using the original vectorised formula.
    from rack import native, A, I, D, bind
    fn=getattr(native,'fv_partial',None)
    if fn is None:return None,None
    array=np.ctypeslib.ndpointer(dtype=np.float64,ndim=1,flags='C_CONTIGUOUS')
    bind(fn,None,A,I,array,array,I,array,*([D]*10))
    return fn,np.sin(np.arange(65537)*(2*np.pi/65536))

@functools.lru_cache(3)
def _motion(k):
    t=np.arange(F*17,dtype=float)/F
    return t+.00051*np.sin(2*np.pi*.36*t+k*1.7)+.00073*(1-np.exp(-23*t))

@functools.lru_cache(24)
def _rise(seconds):
    # At 24 time constants the remaining error is below single precision.
    t=np.arange(min(17*F,math.ceil(24*F*seconds)),dtype=float)/F
    return (1-np.exp(-t/seconds))**.54

# A four-bell chord has twelve independent strike variants. This cache
# holds only the dry resonators. No pan, CC, room or project data enters it.
@functools.lru_cache(24)
def bell(k,nn,body=1.,tierce=1.,contact=1.,sustain=1.):
    n=F*17; r=np.random.default_rng(1566+k)
    a=np.zeros((n,2),'f')
    f=440*2**((nn-69)/12)
    # Mode ratio, strength, decay constant, beat frequency, rise of the bronze.
    # Partial ratio, level, decay, tuning split and attack approximate paired bell modes.
    modes=[(.500,1.10,5.16,.181,.115),(.996,1.04,4.58,.34,.051),
           (1.190,.79,3.11,.37,.049),(1.498,.31,2.44,.52,.039),
           (2.001,1.21,2.92,.56,.018),(2.521,.24,1.27,.89,.013),
           (2.675,.57,1.71,.77,.012),(2.994,.58,1.57,1.22,.010),
           (3.271,.45,1.37,1.3,.008),(3.873,.46,1.24,1.74,.007),
           (4.093,.61,1.18,1.41,.007),(4.99,.43,1.23,2.13,.005),
           (5.306,.24,.97,1.08,.004),(5.979,.31,.77,2.35,.003),
           (6.535,.30,.68,1.73,.005),(7.037,.26,.71,3.11,.004),
           (8.28,.23,.56,2.4,.003),(9.40,.22,.42,4.52,.003),
           (10.66,.18,.35,4.31,.002),(13.66,.13,.23,5.09,.002),
           (15.34,.12,.22,8.71,.002),(19.48,.095,.17,9.15,.002),
           (24.82,.077,.14,10.3,.002),(35.37,.041,.10,12.5,.001)]
    kernel,table=_kernel()
    motion=_motion(k)
    for j,(ratio,vol,life,split,rise) in enumerate(modes):
        if j>=3:life*=1.54;vol*=1.73 if j>5 else 1.26
        life*=sustain
        if j in (0,1):vol*=body
        if j==2:vol*=tierce
        if ratio*f>19500:continue
        nt=min(n,int((life*6.7+.1)*F))
        v=ratio*f
        # Slight motion of the swinging bell, and independently split transverse modes.
        sides=[]
        for side in [-1,1]:
            freq=v+side*split*.5
            angle=r.uniform(-2.8,2.8)
            if j<2:angle=j*.91+.42*side+k*.6-2*np.pi*freq*motion[0]
            strength=(1.0 if side==1 else r.uniform(.38,.72))*r.uniform(.94,1.06)
            spread=(.065 if j<2 else .27 if j<5 else .64)*side
            sides.append((freq,angle,strength,spread))
        if kernel is not None:
            ramp=_rise(rise)
            scale=65536/(2*np.pi)
            args=[p for hz,ph,g,offset in sides for p in (65536*hz,ph*scale,g,offset*scale)]
            kernel(a,nt,motion,ramp,len(ramp),table,math.exp(-1/(life*F)),vol,*args)
        else:
            u=np.arange(nt,dtype=float)/F
            envelope=vol*np.exp(-u/life)*(1-np.exp(-u/rise))**.54
            for hz,ph,g,offset in sides:
                phase=2*np.pi*hz*motion[:nt]+ph
                a[:nt,0]+=g*envelope*np.sin(phase+offset)
                a[:nt,1]+=g*envelope*np.sin(phase-offset)
    a/=rms(a[:F])
    metal=a.copy()
    # The contact is a thud into cast metal. Leave space for the radiated sound to develop.
    m=F*6
    gong=layer('gong',0,m,.585+r.uniform(-.029,.026))
    hit=layer('bd',k%4,m,.714)
    bellhit=layer('bells',0,m,(f/261.626)*.998)
    w=filt(gong,100,1950)*.87+filt(gong,210,670)*.71
    w+=filt(bellhit,90,1890)*.76
    lip=layer('bells',0,m,(f/261.626)*2.002)
    a[:m]+=filt(lip,304,3950)*shape(m,[0,.09,.25,1.2,3.5,6],[1.16,.98,.57,.35,.1,0])
    a[:m]+=w*shape(m,[0,.07,.27,.65,1.8,4.7,6],[1.01,.89,.58,.37,.16,.02,0])
    a[:m]+=filt(hit,32,598)*shape(m,[0,.07,.17,.43,6],[1.15,.71,.28,0,0])
    x=filt(r.standard_normal((m,2),dtype='f'),93,1000)
    a[:m]+=x*shape(m,[0,.01,.033,.12,.6,6],[.65,1.95,.97,.42,0.,0.])
    a=metal+(a-metal)*contact
    return startend(a,.0024,2.)/max(.001,rms(a[:F//2]))
