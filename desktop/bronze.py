"""Playable metallic percussion. Generated modes plus an optional user-owned strike.
No paths, recorded performances or particular scales are built into the voice.
"""
import functools
import numpy as np
import soundfile as sf
from scipy import signal
from library import F, must, media

KEY = 'bronze'
# The dry strike and diffusion are parameterised independently.
def description(param):
    return dict(name='鋳鐘・共鳴打楽器',kind='instrument',format='native',vendor='Fugavia',params=[
        param('impact','打撃の強さ',-15,12,3,.5,'dB'),
        param('edge','金属の輝き',-18,12,1,.5,'dB'),
        param('body','胴の低音',-18,9,0,.5,'dB'),
        param('third','第三音（0で切）',0,4,0,1,'半音'),
        param('spread','うなり',0,2,.83,.01,''),
        param('decay','減衰の長さ',.25,3,1,.05,'倍'),
        param('tail','余韻の長さ',2,14,10,.25,'秒'),
        param('room','空間の広がり',0,100,36,1,'%'),
        param('field','打音素材',0,100,63,1,'%')])

def amp(db):
    return 10.**(db/20)
def rms(x):
    return max(1.e-8,float(np.mean(np.square(x),dtype=np.float64))**.5)
def bp(x,a,b):
    return signal.sosfilt(signal.butter(3,[a,b],fs=F,btype='bandpass',output='sos'),x,axis=0)
def source(doc,t):
    if not t.get('mallet'):
        return None
    p=media(doc['id'],t['mallet'])
    st=p.stat()
    return str(p),st.st_mtime_ns,st.st_size
@functools.lru_cache(maxsize=4)
def material(signature):
    with sf.SoundFile(signature[0]) as w:
        must(w.channels in (1,2) and w.samplerate==F and 256<=len(w)<=F*3)
        x=w.read(dtype='float32',always_2d=True).mean(1)
    must(np.isfinite(x).all())
    return x

def tower(sig,hz,base,t):
    """Retain the metal-on-metal onset. Translate the dominant resonances
    independently, so changes of register need not stretch the hammer noise."""
    x=material(sig)
    u=np.arange(len(x))/F
    raw=bp(x,65,9500)
    spectrum=np.fft.fft(raw*np.minimum(1,(u[-1]-u)/.06))
    freq=np.fft.fftfreq(len(raw),1/F)
    spectrum[freq<0]=0
    sound=np.zeros_like(t)
    # Pitch is the perceived strike tone. Hum and nominal flank it by octaves.
    for center,target,level,tau in [(.5,.5,.6,2.5),(1,1,1.,2.2),(1.5,1.5,.45,1.5),
                                    (2,2,1.,1.75),(3,3,.7,1.1),(4,4,.62,.85),
                                    (5.14,5.15,.49,.2),(6.4,6.38,.41,.14),(7.64,7.6,.38,.13)]:
        radius=min(.12*base,max(5,center*base*.042))
        a=max(1,int((base*center-radius)*len(x)/F))
        b=min(len(x)//2,int((base*center+radius)*len(x)/F)+1)
        if a>=b or hz*target>13000:continue
        peak=a+np.argmax(abs(spectrum[a:b]))
        width=max(3,min(22,base*.044*center))
        z=2*np.fft.ifft(spectrum*np.exp(-.5*((freq-freq[peak])/width)**4))
        m=min(len(x),len(t))
        sound[:m]+=level*np.exp(-u[:m]/tau)*(z[:m]*np.exp(2j*np.pi*(target*hz-freq[peak])*u[:m])).real
    sound*=np.minimum(1,t/.006)*np.clip((u[-1]-t)/.22,0,1)
    edge=bp(x,550,8600)
    n=min(round(.31*F),len(edge),len(t))
    click=edge[:n]*np.exp(-t[:n]/.086)*np.minimum(1,t[:n]/.002)*np.minimum(1,(t[n-1]-t[:n])/.03)
    sound*=.8/rms(sound[:F//3])
    sound[:n]+=click*(.45/rms(click))
    return sound

@functools.lru_cache(maxsize=24)
def strike(note,variation,settings,sig,base):
    # Fixed seeds give identical results during seeking, playback and export.
    s=dict(settings)
    key=min(92,max(22,note))
    hz=440*2**((key-69)/12)
    gen=np.random.default_rng(7919*key+variation)
    length=s['tail']
    t=np.arange(round(length*F))/F
    out=np.zeros((len(t),2),'f')
    body=amp(s['body'])
    edge=amp(s['edge'])
    modes=[(.5,.86*body,3.35),(1,1.14,2.59),(1.49831,.34,1.37),(2,1.65,2.28),
           (2.997,.70,1.29),(4.003,.72,1.45),(5.137,.43,.20),(5.996,.65,.86),
           (6.382,.45,.135),(7.59,.44,.14),(8.007,.69,.70),(9.237,.29,.177),
           (10.26,.35,.16),(11.989,.48,.61),(12.9,.21,.13),(15.341,.19,.12),
           (16.008,.31,.32),(17.81,.24,.089),(20.32,.22,.10),(23.24,.17,.088),
           (25.9,.17,.08),(28.83,.14,.083),(31.24,.11,.09),(35.83,.06,.056)]
    if s['third']>0:modes.append((2**(s['third']/12),.54,1.68))
    for i,(r,g,life) in enumerate(modes):
        f=hz*r
        if f>15400:continue
        life*=s['decay']**(.5 if i>5 else 1)*(196/hz)**.19
        n=min(len(t),int(F*life*6.5))
        u=t[:n]
        phase=gen.uniform(-np.pi,np.pi)
        tau=(.042,.025,.018,.009)[i] if i<4 else .0016
        envelope=g*np.exp(-u/life)*(-np.expm1(-u/tau))**.72
        envelope*=1+.118*np.sin(phase+u*gen.uniform(3,9))
        envelope*=1+(edge-1)*np.clip((f-610)/930,0,1)
        split=s['spread']*(.16+f*.0014)*gen.uniform(.69,1.37)
        for side,weight in ((-1,.85),(1,.51)):
            a=env_wave(u,envelope*weight,f+side*split*.5,phase+side*.79)
            pan=side*min(.34,.00022*f)
            out[:n,0]+=a*(1-pan)
            out[:n,1]+=a*(1+pan)
    out/=rms(out[:F//3])
    if sig and s['field']:
        wet=tower(sig,hz,base,t)
        out+=wet[:,None]*s['field']*.016
    # Clapper, crown and short non-harmonic rim modes share one onset.
    n=int(.245*F)
    u=t[:n]
    tap=np.zeros(n)
    for a,b,strength,life in [(220,1180,.26,.031),(1280,4150,.28,.033),(4180,8100,.105,.019)]:
        v=bp(gen.normal(size=n),a,b)
        tap+=v*(strength/rms(v))*np.exp(-u/life)
    for i in range(68):
        f=gen.uniform(1290,6700)
        tap+=np.sin(2*np.pi*u*f+gen.uniform(-2,2))*np.exp(-u*gen.uniform(13,46))*.061
    out[:n]+=tap[:,None]*edge*amp(s['impact']*.6)*np.minimum(1,u[:,None]/.001)
    out*=np.interp(t,[0,.004,.065,.23,.44],[0,amp(s['impact']),amp(s['impact']*.78),1,1])[:,None]
    out/=rms(out[int(.12*F):int(.37*F)])
    if s['room']:
        wet=np.zeros_like(out)
        for ms,pan,g in [(24,-.48,.29),(41,.45,-.19),(73,-.31,.17),(107,.32,.14),(169,-.32,-.14)]:
            k=round(ms*F*.001)
            wet[k:]+=out[:-k]*[g*(1-pan),g*(1+pan)]
        for a,b,life,g in [(52,410,.54,.68),(410,1820,.392,.62),(1820,7650,.284,.43)]:
            n=int(F*1.85)
            ir=bp(gen.normal(size=(n,2)),a,b)
            ir*=((1-np.exp(-np.maximum(t[:n]-.023,0)*21))**2*np.exp(-t[:n]/life))[:,None]
            for ch in (0,1):
                wet[:,ch]+=signal.oaconvolve(out[:,ch],ir[:,ch]*g/np.linalg.norm(ir[:,ch]))[:len(t)]
        out+=wet*(s['room']*.011)
    # Stereo-linked soft knee for the clapper only. The other tracks retain their level.
    crest=np.max(abs(out),axis=1)
    mask=crest>2.55
    out[mask]*=((2.55+1.02*np.tanh((crest[mask]-2.55)/1.02))/crest[mask])[:,None]
    # Long bass modes often outlive the sample budget. Taper their *whole*
    # late field, preserving the attack and reaching silence without a hard gate.
    hold=min(1.05,length*.24)
    u=np.clip((t-hold)/(length-hold),0,1)
    fade=np.exp(-4.75*u**1.25)*np.cos(np.maximum(0,(u-.67)/.33)*np.pi/2)**2
    out*=fade[:,None]
    return out

def env_wave(t,g,f,phase):
    return g*np.sin(phase+2*np.pi*f*(t+.00024*(1-np.exp(-47*t))+.000145*np.sin(t*2.38)))

def section(pitch,take,duration,offset,count,params,sig=None,base=130.81):
    v=strike(pitch,take%3,tuple(sorted(params.items())),sig,base)
    n=min(count,len(v)-offset)
    out=np.zeros((count,2),'f')
    if n>0:
        time=(offset+np.arange(n))/F
        # A written release damps ringing before an incompatible chord.
        fade=np.exp(-np.maximum(0,time-duration)*12)*np.clip((duration+.8-time)/.08,0,1)
        out[:n]=v[offset:offset+n]*fade[:,None]
    return out
