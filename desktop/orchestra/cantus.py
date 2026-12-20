"""Local, user-installed singing voice. Cache complete phrases with timing."""
from .stage import BASE, F, np, json, sys
import os, threading, hashlib
from scipy import signal
from pathlib import Path
from functools import lru_cache
from . import profiles
profile=profiles.verified_model()
V=BASE/profile['model']
hop=512
files=json.loads((V/'files/phonemes.json').read_text())
guard=threading.Lock()
@lru_cache(1)
def verify():
    path=BASE/profile['module']
    if str(path) not in sys.path:sys.path.insert(0,str(path))
    import onnxruntime as ort
    if not Path(ort.__file__).resolve().is_relative_to(path):raise ValueError('歌声ランタイムが異なります')
    return True

def syllable(text):
    v=next((i for i,x in enumerate(text) if x in 'aeiou'),-1)
    if v<0 or any('it/'+x not in files for x in (text[:v],text[v],text[v+1:]) if x):return 'a'
    return text

def sing(rows,kind,steps):
    stamp=hashlib.sha256(json.dumps([4,profiles.local()['voiceIndex'],rows,kind,steps],separators=(',',':')).encode()).hexdigest()
    folder=BASE.parents[1]/'devices/vocal-cache'
    if folder.resolve()!=folder:raise ValueError('歌声キャッシュの場所を確認してください')
    folder.mkdir(exist_ok=True,parents=True)
    dest=folder/(stamp+'.f32')
    with guard:
        if dest.is_file() and dest.resolve()==dest and 8<dest.stat().st_size<=F*50*4:
            y=np.fromfile(dest,'<f4')
            if np.isfinite(y).all():return y
        verify()
        notes=[(b/F,d/F,n,syllable(syl)) for b,d,n,syl in rows]
        dur=sum(notes[-1][:2])/4
        x=render(notes,dur,kind=kind,seed=int(stamp[:7],16),steps=steps)
        tmp=folder/(stamp+'.'+os.urandom(8).hex())
        with tmp.open('xb') as f:x.astype('<f4').tofile(f)
        os.replace(tmp,dest)
        return x

models={}
def run(a,**kwargs):
 import onnxruntime as ort
 if a not in models:
    ort.set_default_logger_severity(3)
    o=ort.SessionOptions();o.intra_op_num_threads=5;o.inter_op_num_threads=1
    o.add_session_config_entry('session.intra_op.allow_spinning','0')
    o.enable_mem_pattern=False
    path=V/'files'/(a+'.onnx') if a!='voc' else V/'dsvocoder'/profile['vocoder']
    models[a]=ort.InferenceSession(path.read_bytes(),sess_options=o,providers=['CPUExecutionProvider'])
 return models[a].run(None,kwargs)
def array(a):return np.asarray([a],dtype=np.float32)
def ints(a):return np.asarray([a],dtype=np.int64)
def render(txt,dur=8,shift=0,kind=0,seed=101,steps=12,debug=False):
    import onnxruntime as ort
    Q=1
    bar=4
    ort.set_seed(seed)
    r=np.random.default_rng(seed);un=r.uniform
    notes=txt
    lead=.31
    n=round((dur*bar+lead+.34)*F/hop)
    t=np.arange(n)*hop/F-lead
    pitch=np.ones(n)*float(notes[0][2]+shift)
    scale=np.ones(n)
    last=0;prev=notes[0][2]+shift
    pts=[]
    for j,(pos,beats,no,syl) in enumerate(notes):
        note=no+shift
        start=pos*Q+un(-.013,.013)
        end=(pos+beats)*Q
        islong=beats>=1.3
        hasgap=j==0 or start-last>.09
        vowel=next(k for k,c in enumerate(syl) if c in 'aeiou')
        cons,v,coda=syl[:vowel],syl[vowel],syl[vowel+1:]
        def emit(at,ph):
            if ph=='':return
            sample=int(round((lead+at)*F/hop))
            if pts and pts[-1][0]>=sample:pts[-1]=(sample-1,pts[-1][1])
            pts.append((sample,ph))
        cstart=start-un(.055,.083)*(1.19 if cons in ['s','sh','f'] else 1.)
        if hasgap:emit(-lead if not j else last-.01,'SP')
        emit(cstart,cons)
        emit(start,v)
        if coda:emit(end-.095,coda)
        dt=t-start
        # Linked notes have a narrow slide. An entry after a breath settles upwards.
        tm=un(.019,.03)
        diff=prev-note
        if hasgap:diff=-un(.43,.94)
        q=note+un(-.076,.078)+diff*.5*(1-np.tanh((dt+.029)/tm))
        q+=un(.08,.23)*np.exp(-((dt-.027)/.048)**2)
        q-=un(.07,.22)*np.exp(-((t-end+.027)/.038)**2)
        q+=un(.12,.27)*np.sin(2*np.pi*un(5.1,6.0)*dt+un(-3,3))*np.clip((dt-.10)*4,0,1)
        mask=t>=(cstart-.036 if not hasgap else cstart-.14)
        pitch[mask]=q[mask]
        scale[mask]=(.96 if pos%1==0 else .89)+.12*np.sin(np.clip(dt[mask]/max(.001,end-start),0,1)*np.pi)
        prev=note;last=end
    emit(last,'SP')
    # Enforce positive phoneme spans for runs of very fast notes.
    if n<=len(pts):raise ValueError('歌声の音符が短すぎます')
    ordered=[]
    for i,(frame,ph) in enumerate(pts):
        ix=0 if not i else min(n-len(pts)+i,max(frame,ordered[-1][0]+1))
        ordered.append((ix,ph))
    pts=ordered
    # A stable offset of a few cents per part separates unisons without changing the score.
    pitch+=.039*np.sin(t*12+kind)+[-.025,.042,.019,-.045][kind%4]
    f0=array(440*2**((pitch-69)/12))
    tokens=ints([files[p if p=='SP' else 'it/'+p] for _,p in pts])
    langs=ints([0 if p=='SP' else 6 for _,p in pts])
    lens=ints(np.diff([a for a,b in pts]+[n]));assert lens.min()>=1 and lens.sum()==n
    emb=lambda path:np.broadcast_to(np.fromfile(V/path/'embeds'/profile['embedding'],dtype='<f4'),(1,n,384)).copy()
    ling=run('linguistic-variance',tokens=tokens,languages=langs,ph_dur=lens)[0]
    flat=np.zeros((1,n),dtype='f')
    breath,tension=run('variance',encoder_out=ling,ph_dur=lens,pitch=array(pitch),breathiness=flat,tension=flat,retake=np.ones((1,n,2),dtype=bool),spk_embed=emb('dsvariance'),steps=np.array(7,dtype='int64'))
    if debug:print('breath',np.percentile(breath,[5,45,97]),'tension',np.percentile(tension,[5,45,97]),flush=True)
    # Breath and tension follow the four registers so quiet consonants remain audible.
    breath+=np.float32([-2.4,-.65,-2.2,-1.4][kind])
    tension+=np.float32([.37,.21,.30,.12][kind])
    # Lower registers use darker formants. Small timing offsets avoid coincident consonants.
    mel=run('acoustic',tokens=tokens,languages=langs,durations=lens,f0=f0,tension=tension,breathiness=breath,gender=flat+np.float32([0,-.55,-1.93,-3.65][kind]),velocity=flat+np.float32([1.,1.07,.94,1.03][kind]),spk_embed=emb(''),depth=np.array(.3,dtype='f'),steps=np.array(steps,dtype='int64'))[0]
    x=run('voc',mel=mel,f0=f0)[0].flatten()
    assert np.isfinite(x).all()
    x=signal.sosfilt(signal.butter(2,[95,15400],fs=F,btype='bandpass',output='sos'),x).astype('f')
    x*=np.interp(np.arange(len(x))/F-lead,t,scale)
    x[:1650]*=np.linspace(0,1,1650);x[-4851:]*=np.linspace(1,0,4851)
    a=int(lead*F); b=a+int(last*F)
    if debug:print(mel.shape,x.shape,x.max(),np.sqrt(np.mean(x[a:b]**2)),flush=True)
    x=x/max(1e-6,np.sqrt(np.mean(x[a:b]**2)))
    return x