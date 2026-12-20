"""Picked bass and close drum microphones."""
from .stage import *
from . import stage as st
def norm(y):return y/max(.0001,rms(y[:F//8]))
@functools.lru_cache(216)
def pluck(nn,mode,k):
    bass=mode=='pick'
    palm=mode in ['mute','tight']
    length=.5 if palm else (2.99 if bass else 3.2)
    rate=F
    n=int(rate*length)
    t=f32(n)/rate
    r=np.random.default_rng(9677+nn*7+39*k)
    y=np.zeros((n,2),'f')
    f=440*2**((nn-69)/12)
    for ch in range(1 if bass else 2):
        # Pickup aperture and displacement at the bridge, pick position, string stiffness.
        y0=np.zeros(n,'f')
        flip=1 if k%2==0 else -1
        offset=0 if not ch else r.uniform(.004,.012)
        for j,(ratio,vol) in enumerate([(1.,1.)] if bass or mode=='tight' else [(1.,1.),(1.4983,.78 if not palm else .41),(2.001,.49 if not palm else .13)]):
            lag=offset+r.uniform(.0019,.0048)*j
            u=np.maximum(0.,t-lag)
            fr=f*ratio*2**(r.uniform(-3.6,3.6)/1200)
            pitch=fr*(u+(.00039 if palm else .00067)*(1-np.exp(-28*u)))
            pitch+=.008*np.sin((2*pi*r.uniform(3.7,5.1))*u)
            pos=r.uniform(.072,.17) if not bass else r.uniform(.16,.27)
            pickup=r.uniform(.032,.059) if not bass else .11
            bend=r.uniform(.000014,.000043)
            # Higher modes decay faster on the damped strings.
            nmode=24 if palm else 35 if bass else 32
            disp=np.zeros(n,'f')
            for h in range(1,nmode+1):
                coef=np.sin(pi*h*pickup)*np.sin(pi*h*pos)*h**(-1.12)
                decay=(14.4+1.46*h if palm else .44+.15*h+.003*h*h)
                if not palm and h>=8:stop=min(n,int((lag+6.6/decay)*rate))
                else:stop=n
                gain=np.exp(-u[:stop]*decay)
                disp[:stop]+=np.cos((h*2*pi*(1+bend*h*h))*pitch[:stop]+r.uniform(-.19,.19))*coef*gain
            y0+=disp*vol*np.clip(u*1200.,0,1)*flip
        u=np.maximum(0,t-offset)
        pick=filt(r.standard_normal(n,dtype='f'),1170 if not bass else 720,6600)
        rasp=filt(r.standard_normal(n,dtype='f'),450,2800)
        attack=pick*np.exp(-u*136)*.105+rasp*np.exp(-u*38)*.032
        y0+=attack*np.clip(u*2200.,0,1)
        y[:,0]=y[:,1]=norm(y0)
    return y
def electric(player,e,d):
    bass=e.inst=='ebass';palm=e.style in ('mute','tight')
    iteration=player.rr[e.inst,'strum'];player.rr[e.inst,'strum']+=1
    k=(iteration if not palm else iteration+1)%4
    data=pluck(e.nn,e.style if not bass else 'pick',k)
    rel=.036 if palm else .042 if bass else .066
    n=min(len(data),round(F*(d+rel)))
    a=data[:n].copy()
    if palm:
        a*=shape(n,[0,.017,.062,.109,.22,.42],[1.11,1.08,.83,.57,.094,.012])
    else:
        a*=shape(n,[0,.012,.075,.31,1.1,2.86],[1.13,1.09,.90,.82,.76,.56])
    return startend(a,.0009,rel),0.
@functools.lru_cache(24)
def shell(ins,k):
    # The take number seeds a short noise transient so the same hit survives a seek.
    rng=np.random.default_rng(7825+k)
    length={'kick':.35,'sn':.46}[ins]
    n=int(F*length)
    t=f32(n)/F
    w=rng.standard_normal(n,dtype='f')
    if ins=='kick':
        phase=2*pi*((54+k*.32)*t+1.45*(1-np.exp(-84*t))+.39*(1-np.exp(-574*t)))
        x=np.sin(phase)*np.exp(-13.8*t)
        x+=np.sin(phase*1.92)*np.exp(-38*t)*.44
        tap=norm(filt(w,1950,7310))
        x+=tap*(np.exp(-191*t)*.56+np.exp(-58*t)*.14)
        y=stereo(filt(np.tanh(x*1.86),32,8500))
    else:
        shell=2*pi*((181+1.3*k)*t+.56*(1-np.exp(-101*t)))
        tone=.64*np.sin(shell)*np.exp(-23*t)+.29*np.sin(1.72*shell)*np.exp(-28*t)
        air=norm(filt(w,1310,14600))*np.exp(-16*t)
        stick=norm(filt(w,680,2390))*np.exp(-92*t)
        src,sr,_=raw('sn',k%len(st.bank['sn']))
        idx=np.minimum(len(src)-1,np.arange(n)*sr/F*(.87+.013*k)).astype(int)
        y=src[idx]*.53+stereo(tone+air*.49+stick*.46)
        y=filt(np.tanh(y*1.6),111,15000)
    return startend(norm(y),.00051,.12)
def kit(player,e):
    k=player.rr[e.inst]%4;player.rr[e.inst]+=1
    return shell(e.inst,k).copy(),0.