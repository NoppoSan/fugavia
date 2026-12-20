"""Local inference for known model data only. No user-provided graph or custom op."""
from pathlib import Path
import sys, hashlib, zipfile, io, tempfile
from library import APP, F, must  # Configures the local wheel directory before NumPy.
import numpy as np
from scipy import signal, ndimage

MODELS=APP/'support/models'
DEM='htdemucs_6s.onnx'
PITCH='nmp.onnx'
DIGESTS={DEM:'48f8e84945579f8ab340e083339e9221e03785dbe733a52c388200b6d3ca779a',
         PITCH:'2c3c1d144bfa61ad236e92e169c13535c880469a12a047d4e73451f2c059a0ec'}
BASIC='738adb503aae7fdfc7d1e1511aa0ce35052315f260a19531ef4c356708425db0'
LABELS=['打楽器','ベース','その他の楽器','歌声・コーラス','ギター','ピアノ']

def verify(name,data):
    must(hashlib.sha256(data).hexdigest()==DIGESTS[name],'解析モデルの照合に失敗しました。再導入してください。')
    return data

def install(folder):
    """Validate both local files before installing. No download or package execution."""
    folder=Path(folder).resolve()
    def source(name,limit):
        path=folder/name
        must(path.is_file() and path.resolve()==path and path.stat().st_size<=limit,
             'モデルのファイル名とサイズを確認してください。')
        with path.open('rb') as stream:
            return stream.read(limit+1)
    raw=source('basic_pitch-0.4.0-py2.py3-none-any.whl',2000000)
    must(hashlib.sha256(raw).hexdigest()==BASIC,'Basic Pitch の配布ファイルが一致しません。')
    with zipfile.ZipFile(io.BytesIO(raw)) as z:
        pitch=verify(PITCH,z.read('basic_pitch/saved_models/icassp_2022/nmp.onnx'))
        license_text=z.read('basic_pitch-0.4.0.dist-info/LICENSE')
    demucs=verify(DEM,source(DEM,258159782))
    must(MODELS.resolve()==MODELS)
    MODELS.mkdir(exist_ok=True,parents=True)
    def put(name,data):
        file=MODELS/name
        if file.exists():
            must(file.resolve()==file and file.read_bytes()==data,'既存ファイルが異なります。')
            return
        with tempfile.TemporaryDirectory(dir=MODELS) as d:
            p=Path(d)/'verified.bin';p.write_bytes(data);p.rename(file)
    put(PITCH,pitch)
    put('BASIC-PITCH-LICENSE',license_text)
    put(DEM,demucs)

def session(name):
    local=APP/'support/inference'
    src=MODELS/name
    must(src.is_file() and src.resolve()==src and src.stat().st_size<260000000,
         '解析モデルがありません。README のローカル解析の手順を確認してください。')
    if local.is_dir() and local.resolve()==local and str(local) not in sys.path:sys.path.insert(0,str(local))
    try:import onnxruntime as rt
    except ImportError:raise ValueError('ONNX Runtime を導入してください。README のローカル解析を参照。') from None
    opt=rt.SessionOptions()
    opt.intra_op_num_threads=6
    opt.inter_op_num_threads=1
    opt.add_session_config_entry('session.intra_op.allow_spinning','0')
    return rt.InferenceSession(verify(name,src.read_bytes()),opt,providers=['CPUExecutionProvider'])

def split(audio,job,run=None):
    run=run or session(DEM)
    length=343980
    stride=length*3//4
    n=len(audio)
    if n*48>192*1024**2:
        import tempfile, shutil
        must(shutil.disk_usage(tempfile.gettempdir()).free>n*48+128*1024**2,
             '分離作業の一時領域が足りません。')
        # The mapping owns the storage until all stem views are gone.
        with tempfile.TemporaryFile() as temp:
            out=np.memmap(temp,mode='w+',shape=(6,n,2),dtype='f')
    else:
        out=np.zeros((6,n,2),'f')
    total=np.zeros(n,'f')
    fade=np.minimum(1,np.minimum(np.arange(1,length+1),np.arange(length,0,-1))/(length-stride)).astype('f')
    starts=list(range(0,max(n-length,0),stride))+[max(n-length,0)]
    for i,a in enumerate(starts):
        job.phase(f'音を6つに分離　{i+1} / {len(starts)}')
        b=min(n,a+length)
        u=audio[a:b]
        if b-a<length:u=np.pad(u,((0,length-b+a),(0,0)))
        block=run.run(['stems'],{'mix':np.ascontiguousarray(u.T[None],dtype='f')})[0][0]
        job.check()
        must(block.shape==(6,2,length) and np.isfinite(block).all(),'分離結果が不正です')
        out[:,a:b]+=block[:,:,:b-a].transpose(0,2,1)*fade[:b-a,None]
        total[a:b]+=fade[:b-a]
    for a in range(0,n,stride):
        out[:,a:a+stride]/=total[None,a:a+stride,None]
    # Keep each output a model estimate. Do not inject the original mix or residual.
    return out

def detect(audio,net,job,part):
    """Read the 88 note activations and onsets over overlapping, centred windows."""
    mono=audio.mean(axis=1)
    y=signal.resample_poly(mono,1,2)
    if np.max(abs(y))<.0005:return []
    y/=max(float(np.max(abs(y))),.018)
    pad=15*256
    hop=142*256
    data=np.pad(y,(pad,43844))
    result=[]
    starts=range(0,len(y),hop)
    for i,start in enumerate(starts):
        if i%8==0:job.phase(f'{part} の音符を推定　{i+1} / {len(starts)}')
        job.check()
        frames,onsets=net.run(['StatefulPartitionedCall:1','StatefulPartitionedCall:2'],
                              {net.get_inputs()[0].name:data[None,start:start+43844,None]})
        result.append(np.stack([frames[0,15:157],onsets[0,15:157]]))
    frames,onsets=np.concatenate(result,axis=1)
    return _decode(frames,onsets,len(mono)/F,part)

_STEP=256/22050

def _attacks(level,attack,peaks,left,right,previous_end):
    """An activation may precede the attack, or hold through several strikes."""
    cuts=[]
    # An onset may precede sustained activation by up to four frames.
    lo,hi=np.searchsorted(peaks,[max(previous_end,left-4),right-3])
    for at in peaks[lo:hi]:
        at=int(at)
        if cuts:
            prev=cuts[-1]
            # A weak ripple in an already sounding note is not a new strike.
            if attack[at]<max(.52,.65*attack[prev]):continue
            # Replace a weak lead-in when the first clear attack arrives.
            if attack[prev]<.8*attack[at] and np.percentile(level[prev:at],72)<.45:
                cuts.pop()
        cuts.append(at)
    stop=cuts[0] if cuts else right
    if stop-left>=7:
        # Smooth attacks can have no distinct peak. Require sustained support
        # or a clear rise, rather than splitting off the model's leading tail.
        rise=level[left:min(stop,left+10)].max()-level[max(0,left-5):left+1].min()
        if level[left:stop].max()>=.64 or (not cuts and rise>.18):
            cuts.insert(0,left)
    # Follow soft onsets back at most two frames. Keep strong or steep
    # transients on their peak and never split a preceding note again.
    for j,peak in enumerate(cuts):
        if attack[peak]>=.8 or level[peak]<.5:continue
        first=max(left,peak-2,cuts[j-1]+4 if j else 0)
        at=peak
        while at>first and .6*attack[peak]<=attack[at-1]<attack[at]:
            at-=1
        if attack[peak]<.6 or (peak-at==2 and np.max(np.diff(attack[at:peak+1]))<.15):
            cuts[j]=at
    return cuts

def _partial(accepted,k,a,b,strength,attack):
    # Partials 2–6 share an attack with the lower note. Preserve independent
    # octaves with comparable strength, a distinct attack or a longer tail.
    for interval in (12,19,24,28,31):
        # Doubling at the octave is common. A clear upper strike is enough
        # evidence even when its sustained level is much lower.
        if interval==12 and attack>=.65:continue
        for start in range(a-3,a+4):
            lower=accepted.get((k-interval,start))
            if lower is None:continue
            end,weight,onset=lower
            if end+7>=b and weight>1.4*strength and onset>=.9*attack:return True
    return False

def _decode(frames,onsets,seconds,part):
    """Decode note and onset activations together, on the model's frame clock."""
    frames=frames[:int(seconds/_STEP)+1]
    onsets=onsets[:len(frames)]
    cap=6 if part==LABELS[2] else (2 if part in LABELS[1:2] else 5)
    floor=np.sort(frames,axis=1)[:,-cap,None]*.98
    active=(frames>=np.maximum(.19,floor))
    active=ndimage.maximum_filter1d(active,3,axis=0)
    notes=[]
    # Only stronger, already accepted lower notes may explain a weak harmonic.
    # Index by key and start frame so long recordings need no all-pairs scan.
    accepted={}
    for k in range(88):
        if part==LABELS[1] and k>48:break
        edges=np.diff(np.r_[0,active[:,k].astype(int),0])
        level,attack=frames[:,k],onsets[:,k]
        peaks=signal.find_peaks(np.r_[0.,attack,0.],height=.32,distance=4,prominence=.05)[0]-1
        previous_end=0
        for i,j in zip(np.flatnonzero(edges==1),np.flatnonzero(edges==-1)):
            if j-i<4:continue
            right=int(j)
            bounds=_attacks(level,attack,peaks,int(i),right,previous_end)
            previous_end=right
            for a,b in zip(bounds,bounds[1:]+[right]):
                strength=float(np.percentile(level[a:b],72))
                if strength<.24:continue
                if _partial(accepted,k,a,b,strength,attack[a]):continue
                start=a*_STEP
                end=min(seconds,b*_STEP)
                if end-start<.035:continue
                vel=int(np.clip(28+92*strength,28,122))
                accepted[k,a]=(b,strength,attack[a])
                notes.append([start,end,k+21,vel])
    return sorted(notes)

def onsets(audio):
    x=audio.mean(axis=1)
    bands=[]
    for a,b in [(36,140),(165,2200),(5400,15400)]:
        out=signal.sosfilt(signal.butter(3,[a,b],fs=F,btype='bandpass',output='sos'),x)
        amps=np.sqrt(np.mean(np.pad(out**2,(0,-len(x)%220)).reshape(-1,220),axis=1))
        bands.append(np.maximum(0,amps-ndimage.uniform_filter1d(amps,15,origin=7)))
    return np.asarray(bands)

def drums(matrix,seconds):
    result=[]
    for row,key in zip(matrix,[36,38,42]):
        scale=max(.00001,np.percentile(row,99.8))
        peaks=signal.find_peaks(row,distance=10,prominence=scale*.075,height=scale*.105)[0]
        for i in peaks:
            a=max(0.,(int(i)-3)*220/F)
            if a+.03>seconds:continue
            result.append([a,min(seconds,a+(.11 if key==42 else .22)),key,
                           int(np.clip(30+80*np.sqrt(row[i]/scale),31,126))])
    # Merge cross-band detections belonging to one strike, retaining clear simultaneous hits.
    groups=[]
    for row in sorted(result):
        if not groups or row[0]-groups[-1][0][0]>.039:groups.append([])
        groups[-1].append(row)
    out=[]
    for batch in groups:
        a=batch[0][0]
        i=int(a*F/220)
        lo,mid,hi=np.max(matrix[:,i:i+14],axis=1)
        accepted=[]
        for _,b,k,v in batch:
            if k==36 and lo<mid*.75:continue
            if k==38 and (mid<lo*.8 or mid<hi*.4):continue
            if k==42 and hi<max(mid*.105,lo*.035):continue
            accepted.append([a,b,k,v])
        out.extend(accepted or [max(batch,key=lambda z:z[-1])])
    return out

def tempo(matrix):
    x=np.sum(matrix/np.maximum(matrix.max(axis=1,keepdims=True),1e-6),axis=0)
    if len(x)<600 or not x.any():return 120.
    x-=x.mean()
    corr=signal.correlate(x,x,mode='full',method='fft')[len(x)-1:]
    rp=np.linspace(75,195,2401)
    lag=60*F/220/rp
    score=sum(w*np.interp(lag*k,np.arange(len(corr)),corr,right=0) for k,w in [(1,1),(2,.8),(3,.56),(4,.55),(8,.24)])
    return round(float(rp[np.argmax(score)]),2)

if __name__=='__main__':
    if len(sys.argv)!=2:raise SystemExit('Usage: python -m desktop.neural <model-folder>')
    install(sys.argv[1])
