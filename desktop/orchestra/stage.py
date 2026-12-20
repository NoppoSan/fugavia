"""Sample orchestra, small synthesizer and stereo concert hall."""
from pathlib import Path
import math, random, numpy as np
from collections import defaultdict
from . import profiles
BASE=profiles.base()
def pc(n):return ("CCDDEFFGGAAB".index(n[0].upper())+n.count('#')-n.count('b'))%12
def key(n):
    if type(n)!=str:return int(n)
    return 12*(int(n[-1])+1)+pc(n[:-1])
drums={'hat':42,'open':46,'kick':36,'bd':35,'tom':43,'sn':38,'snlo':40,'anvil':56,'tamb':54,'splash':51,'crash':49,'gong':52,
       'frame':45,'tap':63,'shaker':82,'boom':35,'mark':81,'rev':55,'tick':76}

import scipy.signal as dsp
from scipy.ndimage import maximum_filter1d, uniform_filter1d
import soundfile as sf, functools, json, time, sys

from math import pi
F=44100

sus='vt ct atrem reg ped bsn cl tb vln viola vc bass solo trp horn bone oboe flute organ choir'.split()
short='ashort vshort cshort stbr'.split()
pluck='pizz vnpl pno harp bells glock hps timp'.split()
synth='rev sub pulse halo boom kick tick gtr'.split()
# Relative loudness, low cut, high cut, hall send, release. Filter edges retain each
# family's fundamentals and suppress mic rumble/hiss. Release follows bow, breath
# or string damping. The dry player leaves the applied gain and room send to the rack.
setup={
'vln':(.057,175,11100,.37,.23),'viola':(.050,125,10300,.36,.21),'vc':(.064,62,9400,.32,.22),
'bass':(.088,35,6800,.20,.18),'vshort':(.070,168,10800,.26,.17),'cshort':(.086,74,9900,.22,.16),
'solo':(.043,178,11800,.45,.16),'trp':(.048,150,9100,.41,.19),'horn':(.063,92,8800,.43,.22),
'bone':(.070,62,8500,.34,.16),'stbr':(.081,77,8400,.34,.16),'oboe':(.046,159,9800,.45,.16),
'flute':(.064,174,11900,.48,.21),'organ':(.049,67,10200,.41,.26),'choir':(.053,98,9800,.54,.39),
'harp':(.066,74,13700,.43,.44),'glock':(.037,430,10800,.56,.75),'pno':(.074,48,14500,.36,.47),
'bells':(.054,190,12100,.48,1.65),'hps':(.044,116,12500,.28,.16),'pizz':(.072,73,12800,.32,.2),
'vnpl':(.048,125,13200,.35,.17),'timp':(.120,40,7200,.29,.54),'bd':(.155,30,7200,.26,.44),
'tom':(.125,48,11200,.22,.31),'frame':(.122,62,13500,.32,.32),'tap':(.050,104,13800,.24,.24),
'sn':(.109,106,15700,.32,.22),'snlo':(.103,102,13400,.28,.26),'tamb':(.031,760,17800,.26,.18),
'splash':(.042,460,16500,.32,.6),'crash':(.062,189,16000,.39,.9),'anvil':(.042,280,15000,.43,.33),
'hat':(.039,924,16200,.08,.1),'open':(.042,760,16500,.16,.23),'shaker':(.035,1100,16500,.22,.17),
'gong':(.068,60,13100,.47,1.2),'mark':(.033,580,12900,.62,.56),
'sub':(.102,30,8400,.02,.1),'halo':(.047,92,9000,.59,.8),'pulse':(.062,95,9500,.19,.15),
'kick':(.231,34,13500,.04,.12),'boom':(.18,28,11500,.27,.8),'rev':(.052,280,12500,.48,.29),
'tick':(.042,550,14600,.30,.05),'gtr':(.046,95,5100,.13,.078)}
setup.update(vt=(.049,130,11900,.39,.17),atrem=(.049,100,10000,.39,.18),ct=(.052,62,9100,.32,.18),
ashort=(.054,103,10600,.34,.11),bsn=(.052,48,7900,.45,.16),cl=(.053,99,9600,.42,.16),tb=(.058,34,6600,.39,.19),
reg=(.051,42,10300,.44,.18),ped=(.056,28,4800,.38,.26))
def filt(x,flo,fhi,fs=F):
    sos=dsp.butter(2,[flo,min(fs*.47,fhi)],fs=fs,btype='band',output='sos').astype('f')
    return dsp.sosfilt(sos,x,axis=0)
def f32(n):return np.arange(n,dtype='f')
def rms(x):return float(np.mean(x*x,dtype='float64'))**.5
def stereo(x):
    if x.ndim==1:x=x[:,None]
    return np.repeat(x,2,axis=1) if x.shape[1]==1 else x
bank=defaultdict(list)
for i in profiles.available():
    for row in profiles.rows(i):
        if 'delay' in row:
            bank[i].append((row['root'],row['layer'],row['file'],row['cents'],row['delay']))
@functools.lru_cache(maxsize=160)
def raw(i,k):
    nn,dyn,path,c,t=bank[i][k]
    _,lo,hi,_,_=setup[i]
    f=sf.SoundFile(BASE/path);fs=f.samplerate
    y=f.read(int(fs*8.5),dtype='float32',always_2d=True)
    f.close()
    y=stereo(filt(y,lo,hi,fs))
    # Adjust stereo balance and reduce the depth of the baked-in ambience in wide samples.
    a=np.sqrt(np.mean(y**2,axis=0,dtype='float64')).astype('f')
    y*=np.clip(a.mean()/(a+1e-9),.7,1.8)
    m=(y[:,0]+y[:,1])*.5
    sd=(y[:,0]-y[:,1])*(.32 if i in sus else .36)
    y[:,0]=m+sd;y[:,1]=m-sd
    w=int(.01*fs);env=np.mean(y[:len(y)//w*w].reshape(-1,2*w)**2,axis=1)**.5
    ref=env.max()
    if i in sus:
        # Genuine separate quiet and loud recordings, aligned by the body of the attack.
        level=np.percentile(env[:350],77)
        attack=int(np.argmax(env>level*(.73 if i in ('vln','vc','viola','bass') else .57)))
        pre=min(attack,11 if i in ('choir','vln') else 7)
        y=y[(attack-pre)*w:]
        anchor=pre*.009
        scale=max(level,.45*ref)
    elif i in short or i in pluck:
        attack=np.argmax(env>.43*ref)
        trim=max(0,attack-5)
        anchor=min(.044,(attack-trim)*.008)
        y=y[trim*w:]
        scale=max(.44*ref,rms(y[:int(fs*(.13 if i in short else .21))]))
    else:
        anchor=min(.018,t*.00085)
        scale=max(.36*ref,rms(y[:int(fs*.105)]),rms(y)*.8)
    y*=1./max(scale,.000001)
    return y,fs,anchor
def startend(y,att,rel):
    nt=len(y);n1=min(int(att*F),nt//2);n2=min(int(rel*F),nt-n1)
    if n1>0:y[:n1]*=(np.sin(f32(n1)*1.57079/n1)**2)[:,None]
    if n2>0:y[-n2:]*=(np.sin(f32(n2)[::-1]*1.57079/n2)**2)[:,None]
    return y
def shape(n,x,y):
    return np.interp(f32(n),np.array(x)*F,y).astype('f')[:,None]
def extend(y,size):
    if len(y)<24 or size>F*125:raise ValueError('音域または保持時間を確認してください')
    while len(y)<size:
        loop=y[int(len(y)*.23):int(len(y)*.81)]
        w=min(len(loop)//3,F//4)
        x=f32(w)[:,None]/w
        mix=y[-w:]*np.sqrt(1-x)+loop[:w]*np.sqrt(x)
        y=np.concatenate([y[:-w],mix,loop[w:]])
    return y
class Player:
 def __init__(self,s):
    self.song=s;self.r=random.Random(5041+s.idx);self.gen=np.random.default_rng(s.idx+4985);self.rr=defaultdict(int)
 def choose(self,i,n,vel,dur,st):
    dynamic=vel>.61
    if i=='pno':dynamic=vel>.76
    if i in ('vln','vc'):dynamic=st in ('lead','solo','marc') or dur<.52 or vel>.49
    if i=='horn':dynamic=vel>.68 or st=='marc'
    if i in ('sn','tom','snlo','bd','tamb','crash','hat'):dynamic=vel>.68
    def score(item):
        nn,dyn,path,c,t=item
        return abs(nn-n)+.81*abs(dynamic-dyn)
    best=min(map(score,bank[i]))
    indices=[j for j,it in enumerate(bank[i]) if score(it)==best]
    k=indices[self.rr[i,n]%len(indices)]
    self.rr[i,n]+=1
    return k
 def note(self,e,d):
    i=e.inst;n=e.nn;v=e.vol
    if i in synth:return self.make(e,d)
    k=self.choose(i,n,v,d,e.style)
    base,dyn,path,c,t=bank[i][k];src,fs,anchor=raw(i,k)
    rel=setup[i][-1]
    dt=self.r.uniform
    cents=dt(-2.4,2.4) if i in sus else dt(-5,5) if i in short else dt(-1.1,1.1)
    if i in drums:cents=dt(-35,35)
    speed=fs/F*2**((n-base+(cents-c*.86)/100)/12)
    anchor=anchor/speed*fs/F
    length=d+anchor
    start=0
    if i in sus:
        if e.style in ('lead','solo') and d<.48:
            anchor=min(.042,anchor);rel=min(.14,.55*d)
            if i in ('vln','vc','viola','solo','oboe','cl','flute','horn','bsn','reg','organ'):start=int(fs*dt(.24,.72))
        elif e.style=='legato':
            anchor=.034;rel=min(.146,d*.35);start=int(fs*dt(.38,1.12))
        elif e.style=='pad':
            rel=min(.44,rel*1.47)
        elif e.style in ('lead','solo','marc'):
            rel=min(rel,.19,d*.39)
        length=d+anchor+rel*.83
    if i in short:
        length=max(.145,min(.61,d+anchor+.16))
        rel=min(.135,length*.54)
    size=int((length+(0 if i in sus+short else rel))*F)
    if i in sus and size*speed+start>(len(src)*.79):
        src=extend(src[:round(len(src)*.79)],int(speed*size)+start+4)
    if start>=len(src)-4:start=0
    size=min(size,int((len(src)-start-2)/speed))
    idx=f32(size)*speed+start
    # Linear interpolation with pre-filtered, close-spaced source notes.
    ix=idx.astype(np.int32);frac=idx-ix.astype('f')
    y=np.empty((size,2),'f')
    for j in range(2):
        a=src[ix,j];y[:,j]=a+(src[ix+1,j]-a)*frac
    if i in sus:
        soft=e.style=='pad'
        if soft:
            att=min(d*.29,.29 if i!='choir' else .34)
            a,b,c=(.63,1.17,.82)
        else:
            att=min(d*.19,.043 if start else .028)
            a,b,c=(.91,1.08,.90)
        if e.style=='marc':a,b,c=1.15,.93,.79
        u=anchor+d*dt(.45,.72)
        y*=shape(size,[0,anchor+.022,u,anchor+d,anchor+d+rel],[a*.83,a,b,c,c*.62])
        startend(y,att,rel)
        # Keep the foreground legato line even across velocity layers and registers.
        measured=rms(y[int(anchor*F):max(int(anchor*F)+1,int((anchor+d)*F))])
        y*=min(2.15,max(.52,(.99/max(measured,.06))**.83))
    else:
        startend(y,.001 if i in drums else .002,min(rel,size/F*.48))
    return y,anchor

 def make(self,e,d):
    i=e.inst
    amp,lo,hi,send,rel=setup[i]
    if i in ('kick','tick','boom'):d={'kick':.41,'tick':.085,'boom':2.4}[i]
    f=440*2**((e.nn-69)/12)
    n=int(F*(d+rel));t=f32(n)/F
    a=t*2*pi*f;dt=self.r.uniform
    noise=lambda:self.gen.standard_normal(n,dtype='f')
    att=.002
    if i=='sub':
        a+=.22*(1-np.exp(-65*t))
        y=np.tanh(.94*np.sin(a)+.29*np.sin(2*a)+.16*np.sin(3*a)+.10*np.sin(4*a)*np.exp(-t*5))
        y*=.84+.23*np.exp(-t*11);att=.018
    elif i=='halo':
        y=np.zeros((n,2),'f')
        for ch in (0,1):
            for l in range(5):
                a1=a*2**(dt(-9,9)/1200)+dt(-2,2)+np.sin(t*dt(2,6))*.3
                y[:,ch]+=np.sin(a1)+.41*np.sin(2*a1)+.17*np.sin(3*a1)+.088*np.sin(4*a1)+.073*np.sin(6*a1)
        att=min(.75,d*.48)
    elif i=='pulse':
        z=.83*np.exp(-14*t)+.17
        y=(np.sin(a)+.64*np.sin(2*a)+z*(.53*np.sin(3*a)+.31*np.sin(5*a)+.29*np.sin(6*a)+.17*np.sin(9*a)))*np.exp(-t*6)
    elif i=='kick':
        y=np.sin(2*pi*(51*t+1.13*(1-np.exp(-87*t))+.31*(1-np.exp(-452*t))))*np.exp(-10*t)+.16*noise()*np.exp(-190*t)
        y=np.tanh(y*1.52)
    elif i=='boom':
        y=np.sin(2*pi*(35*t+3.5*(1-np.exp(-17*t))))*np.exp(-2.85*t)
        y+=filt(noise(),35,149)*np.exp(-2*t)*3+.16*filt(noise(),174,2600)*np.exp(-8*t)
    elif i=='tick':
        y=(np.sin(a*6.1)+np.sin(a*12.16)+noise()*.31)*np.exp(-104*t)
    elif i=='rev':
        x=raw('crash',0)[0]
        ix=(np.arange(n)*min(.97,(len(x)-1)/n)).astype('i')
        y=x[ix[::-1]]*(np.minimum(t/d,1)**2)[:,None]+np.stack([noise(),noise()],axis=1)*(.32*np.minimum(t/d,1)**3)[:,None]
        y[int(F*d):]*=np.exp(-19*t[:len(y)-int(F*d)])[:,None]
        att=.04
    y=stereo(filt(y.astype('f'),lo,hi))
    y/=max(.0001,rms(y[:round(F*.105)] if i in ('kick','tick','boom','pulse') else y[round(d*F*.78):round(d*F)] if i=='rev' else y[:round(F*d)]))
    return startend(y,att,rel),0.