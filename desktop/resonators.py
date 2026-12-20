"""Original stereo instruments. The string model excites a bank of inharmonic, damped modes."""
from functools import lru_cache
import numpy as np
from scipy import signal,fft
from library import F

PATCHES={'wire_clean':'エレキ・クリーン','wire_amp':'チューブアンプ・ギター','wire_palm':'パームミュート',
         'wa_bridge':'津軽三味線・駒','wa_silk':'十三絃箏','wa_breath':'尺八・息',
         'edm_stack':'ユニゾン・リード','edm_low':'サチュレート・ベース'}
LABELS={k:v+'  モデル合成'for k,v in PATCHES.items()}

@lru_cache(maxsize=112)
def voice(key,n,dyn,r):
    rng=np.random.default_rng(817*int(n)+dyn*10+r)
    metal=key in ('wire_amp','wire_palm')
    wa=key in ('wa_silk','wa_bridge')
    muted=key=='wire_palm'
    length=int(F*(.73 if muted else 2.75))
    t=np.arange(length,dtype='f')/F
    f=440*2**((n-69)/12)
    pick=(.075+.015*r) if metal else .151+.023*r
    def bp(x,lo,hi):
        return signal.sosfilt(signal.butter(2,[lo,hi],btype='bandpass',fs=F,output='sos'),x)
    if key in ('edm_low','edm_stack','wa_breath'):
        a=np.zeros((length,2),'f')
        for side in (0,1):
            ph=f*(t+.000038*np.sin(t*(29+r))+.00014*(1-np.exp(-t*44)))
            if key=='wa_breath':
                p=2*np.pi*f*(t-.0019*(1-np.exp(-t*28))+.00028*np.sin(t*31)*np.minimum(1,t*4))
                breath=bp(rng.normal(size=len(t)),620,7600)
                y=np.sin(p)+(.1+dyn*.04)*np.sin(p*2.005)+.16*np.sin(p*3)+(.063+.19*np.exp(-t*18))*breath
                y*=np.minimum(1,t*18)*(.85+.15*np.sin(30*t+.3*side))
            elif key=='edm_low':
                y=np.tanh((1.4+dyn*.4)*(np.sin(ph*6.283)+.3*np.sin(ph*12.56)+.24*signal.sawtooth(ph*6.28)))
                y=bp(y,27,980+dyn*560)
            else:
                y=sum(signal.sawtooth(ph*2*np.pi*(1+q*.0034+side*.0019)+rng.uniform(-.28,.28)) for q in range(-3,4))
                y=bp(np.tanh(y*.6),78,5500+1650*dyn)
            a[:,side]=y
    else:
        # Sparse impulse spectrum and a time-dependent pick-position notch.
        tlen=fft.next_fast_len(length*2)
        w=np.zeros(tlen//2+1,'complex64')
        for h in range(1,min(121,int(18000/f)+1)):
            hz=h*f*(1+h*h*(.000017 if wa else .000006))
            if hz>=19000:break
            decay=(17 if muted else 2.1 if wa else .98)+h*(.56 if wa else .24)
            scale=np.sin(np.pi*h*pick)*np.sin(np.pi*h*(.69 if wa else .86))*(h**(-1.19+.13*dyn))
            u=hz*tlen/F
            idx=np.arange(max(0,int(u)-80),min(len(w),int(u)+81))
            w[idx]+=scale*np.exp(1j*rng.normal(0,.075))/(decay+2j*np.pi*(idx-u)*F/tlen)
        y=fft.irfft(w,tlen)[:length]
        y/=max(1.e-6,np.max(abs(y)))
        y=np.interp(t+.00022*(1-np.exp(-t*51))+.000042*np.sin(t*32),t,y)
        y+=bp(rng.normal(size=length),1300,11500)*(.04+.024*dyn)*np.exp(-t*148)
        if metal:
            dry=bp(y,68,6900)
            z=signal.resample_poly(dry,2,1)
            z=np.tanh((5+dyn*2.6)*z+.08)-.07983
            z=signal.resample_poly(z,1,2)
            y=bp(z,84,5000)+.67*bp(z,1020,3350)+.29*bp(z,98,278)
        elif wa:
            y+=.72*bp(y,550,1630)
            if key=='wa_bridge':y+=.25*bp(np.tanh(y*8.4),1850,8600)
        else:y=bp(y,64,6300)
        a=np.column_stack([y+.105*np.roll(y,137),y+.116*np.roll(y,209)])
    a*=np.minimum(1,t*660)[:,None]
    a*=np.minimum(1,(t[-1]-t)*8)[:,None]
    a*=.91/max(1.e-6,float(np.max(abs(a))))
    return tuple(np.ascontiguousarray(c,dtype='f')for c in a.T)
