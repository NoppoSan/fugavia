"""Local instrument analysis and example-based timbre search. Never scan executable plugins."""
import math, hashlib, re
from collections import defaultdict
import soundfile as sf
from library import uid, slug, number, media
import numpy as np
from scipy import signal
import engine, equipment, studio
from library import F,Tempo,track,create,must,validate
from desktop import timbres

def mono(x):
    return x.mean(axis=1) if x.ndim==2 else x

def extract(x):
    p=validate(x['doc'])
    tm=Tempo(p)
    t=next(z for z in p['tracks'] if z['id']==x['track'])
    at=round(tm.sec(x['at'])*F)
    n=round(min(6.,tm.sec(x['end'])-tm.sec(x['at']))*F)
    must(at>=0 and n>=F*.05,'0.05秒以上の範囲を選んでください')
    # No need to render the rest of the session or activate other instruments.
    sub={**p,'tracks':[{**t,'mute':False,'solo':True}],'master':0,'fx':[]}
    with engine.Mixer(sub) as m:
        y=m.render(at,n)[0]
    must(np.max(abs(y))>1.e-5,'この区間は無音です。音がある箇所を選んでください。')
    return y

def profile(samples,key=None):
    y=mono(samples)
    peak=max(float(np.max(abs(y))),1e-8)
    hit=int(np.argmax(abs(y)>peak*.05))
    y=y[hit:hit+F*3]/peak
    if len(y)<1024:y=np.pad(y,(0,1024-len(y)))
    env=np.sqrt(np.mean(np.pad(y,(0,-len(y)%220)).reshape(-1,220)**2,axis=1)+1e-12)
    onset=int(np.argmax(env[:90]>=max(env[:90])*.8))
    tail=int(np.flatnonzero(env>=env.max()*.1)[-1])
    high=int(np.argmax(env))
    half=env[high:]
    below=np.flatnonzero(half<half.max()*.32)
    decay=int(below[0]) if len(below) else len(half)
    central=y[max(0,high*220-1024):high*220+8192]
    spec=abs(np.fft.rfft(central*np.hanning(len(central)),16384))
    freq=np.fft.rfftfreq(16384,1/F)
    if key is None:
        ac=signal.correlate(central,central,mode='full',method='fft')[len(central)-1:]
        peaks=signal.find_peaks(ac[:min(len(ac),1100)],height=ac[0]*.22)[0]
        peaks=peaks[peaks>=19]
        hz=F/int(peaks[np.argmax(ac[peaks])]) if len(peaks) else freq[np.argmax(spec[15:1000])+15]
        key=int(np.clip(np.rint(69+12*np.log2(max(20,hz)/440)),21,105))
    hz=440*2**((key-69)/12)
    r=spec/(np.sum(spec)+1.e-10)
    hzmean=float(np.sum(freq*r))
    flat=float(np.exp(np.mean(np.log(spec[4:3800]+1.e-8)))/(np.mean(spec[4:3800])+1.e-8))
    amps=np.array([np.max(spec[abs(freq-hz*i)<max(9,hz*i*.019)],initial=0) for i in range(1,17)])
    amps/=max(1.e-8,float(np.max(amps)))
    edges=[0,100,220,420,810,1600,3300,6800,12000,22051]
    bands=np.histogram(freq,edges,weights=r)[0]
    vec=np.r_[np.sqrt(np.maximum(0,bands))*2.1,amps[:7]*.36,np.log1p(onset)*.22,
              np.log1p(decay)*.14,np.log1p(hzmean)*.32,flat]
    level=np.array([sum(bands[:2]),sum(bands[2:6]),sum(bands[6:])])
    report=dict(key=key,hz=round(hz,1),brightness=round(hzmean),attack=onset*5,
                decay=decay*5,tail=max(0,tail-high)*5,noise=round(flat*100,1),
                harmonics=[round(float(v),3) for v in amps],
                crest=round(float(20*np.log10(1/max(.0001,float(np.mean(y*y))**.5))),1))
    return vec,report,level

def match(samples,pitch=None,drum=False):
    vec,rep,level=profile(samples,pitch)
    candidates=[]
    data=equipment.devices()
    key=rep['key']
    for v in [*engine.VOICES,*data]:
        d=data.get(v)
        if d and (d['kind']!='instrument' or d['format'] not in ('sample','sfz')):continue
        kit=v in timbres.KITS or v in ('kit','taiko') or d and d.get('drum')
        if bool(kit)!=drum:continue
        n=key if not drum else (36 if rep['brightness']<1650 else 38 if rep['brightness']<5000 else 42)
        # Store examples in the same feature space as the reference, k-nearest-neighbour search.
        try:
            tone=engine.pitched(v,n,.45,0,round(F*.72),dict(d) if d else None,{},88,
                                bool(d or v in engine.BANK or v=='kit'))
            if np.max(abs(tone))<.00001:continue
            example,desc,g=profile(tone,n)
            distance=np.linalg.norm(vec-example)
            fix=np.clip(7*np.log10((level+.02)/(g+.02)),-5,5)
            candidates.append(dict(key=v,pitch=n,name=d['name'] if d else engine.VOICES[v],
                score=round(100*math.exp(-.66*float(distance)),1),eq=[round(float(i),1) for i in fix],
                tail=desc['tail']))
        except (OSError,ValueError,RuntimeError):continue
    candidates.sort(key=lambda z:-z['score'])
    return dict(profile=rep,candidates=candidates[:12])

def make_bank(name,groups,license,kit=False,labels=None):
    """Each group contains one root, ordered velocity layers and a list of takes per layer."""
    name=slug(name)
    must(name and groups and len(groups)<=128)
    target=equipment.ROOT/'Instruments'/('Sampler-'+uid())
    must(target.resolve()==target)
    target.mkdir(parents=True)
    rows=[];hashes=[]
    for (switch,k),layers in sorted(groups.items()) if labels else [((None,k),groups[k]) for k in sorted(groups)]:
        keys=sorted(pitch for s,pitch in groups if s==switch) if labels else sorted(groups)
        i=keys.index(k)
        prefix='' if not labels else f'sw_last={switch} sw_label={labels[switch]} '
        tag='' if not labels else f's{switch}_'
        must(type(k)is int and 0<=k<=127 and 1<=len(layers)<=16)
        lo=k if kit else 0 if not i else (k+keys[i-1])//2+1
        hi=k if kit else 127 if i+1==len(keys) else (k+keys[i+1])//2
        for j,takes in enumerate(layers):
            must(1<=len(takes)<=32)
            for rn,a in enumerate(takes,1):
                must(len(rows)<512 and 2<=len(a)<=F*12 and np.isfinite(a).all())
                path=target/f'{tag}n{k}_v{j+1}_rr{rn}.wav'
                sf.write(path,np.clip(a,-.9999,.9999),F,subtype='PCM_24')
                hashes.append(equipment.digest(path))
                rows.append(f'<region> {prefix}lokey={lo} hikey={hi} pitch_keycenter={k} lovel={j*127//len(layers)+1} '
                    f'hivel={(j+1)*127//len(layers)} seq_length={len(takes)} seq_position={rn} '
                    f'ampeg_release=0.28 sample={path.name}')
    path=target/(name+'.sfz')
    identifier=hashlib.sha256(''.join(hashes).encode()).hexdigest()
    path.write_text('// Fugavia '+identifier+'\n'+'\n'.join(rows),encoding='utf8')
    return equipment.register(dict(path=str(path),sha=equipment.digest(path),confirm=True,
            license=license,generated=True,drum=kit))

def synthesize(x):
    # Additive resynthesis, using only measurements. Each dynamic has a distinct spectrum.
    y=extract(x)
    _,d,_=profile(y)
    k=d['key']
    f=440.*2**((k-69)/12)
    length=min(3,max(.7,(d['tail']+d['attack'])/900))
    t=np.arange(round(length*F))/F
    env=np.minimum(1,t/max(.003,d['attack']*.001))*np.exp(-1.15*t/max(.11,d['decay']*.001))
    env[-1400:]*=np.linspace(1,0,1400)
    group=[]
    for j in range(3):
        takes=[]
        for rn in range(3):
            rng=np.random.default_rng(k*100+j*10+rn)
            z=np.zeros((len(t),2))
            for h,a in enumerate(d['harmonics'],1):
                if h*f>20000:continue
                phase=2*np.pi*f*h*(t+.00011*np.sin((25+rn)*t)+(.00007+.00001*j)*np.exp(-t*30))
                p=rng.uniform(0,.3)
                z+=a*(h**(.27*(j-1)))*np.column_stack([np.sin(phase),np.sin(phase+p)])
            z+=rng.normal(size=z.shape)*(.016+d['noise']*.001)*np.exp(-t*14)[:,None]
            z*=env[:,None];z/=(np.max(abs(z))+.00001)*1.05
            takes.append(z)
        group.append(takes)
    return make_bank(x['name'],{k:group},'区間の倍音と時間特性から再合成 · 3段階 × 3テイク')

def sampler(x):
    must(x.get('confirm') is True and number(x.get('root'),0,127))
    count=x['layers']
    must(type(count)is int and 1<=count<=16 and 1<=len(x['paths'])<=128)
    batches=defaultdict(list)
    labels={}
    blocked=references(x['doc'])
    for p in x['paths']:
        path=equipment.local(p)
        must(path.suffix.lower() in ('.wav','.flac','.aif','.aiff'))
        reject_reference(path,blocked)
        stem=path.stem
        articulation=re.fullmatch(r'([A-Ga-g][#b]?-?\d|[0-9]{1,3})_([\w-]{1,24}?)__(.+)',stem)
        switch=None
        if articulation:
            switch=equipment.keyval(articulation[1])
            must(0<=switch<=127 and labels.get(switch,articulation[2])==articulation[2],'奏法キーと奏法名を確認してください。')
            labels[switch]=articulation[2]
            stem=articulation[3]
        m=re.search(r'(?:^|[_ -])([A-Ga-g][#b]?-?\d|[0-9]{1,3})(?=$|[_ -])',stem) if x.get('auto') else None
        root=equipment.keyval(m[1]) if m else int(x['root'])
        batches[switch,root].append(path)
    groups={};size=0
    for (switch,k),files in batches.items():
        must(not labels or (switch is not None and k not in labels),'すべてのファイルに奏法を付け、基準音と別のキーを指定してください。')
        must(len(files)%count==0 and len(files)//count<=32 and 0<=k<=127,'基準音ごとのファイル数を強弱の段階数で割り切れるようにしてください。')
        per=len(files)//count
        key=(switch,k) if labels else k
        groups[key]=[[]for _ in range(count)]
        for j,path in enumerate(sorted(files)):
            size+=path.stat().st_size
            must(size<=260000000,'260 MB までです。')
            equipment.check_audio(path)
            meta=sf.info(path)
            must(8000<=meta.samplerate<=192000 and meta.duration<=12,'サンプルは1つ12秒までです。')
            a,s=sf.read(path,always_2d=True,dtype='float32')
            if s!=F:a=signal.resample_poly(a,F,s,axis=0)
            groups[key][j//per].append(a)
    return make_bank(x['name'],groups,x.get('license','手元の録音'),x.get('drum',False),labels)

def references(p):
    paths=set()
    hashes=set()
    lines=list(p.get('references', []))
    for t in p['tracks']:
        if t.get('sourceRole') in ('stem','vocal'):
            lines.extend(t.get('clips',[]))
    for r in lines:
        paths.add(media(p['id'],r['src']).resolve())
        if r.get('sourceHash'):hashes.add(r['sourceHash'])
    return paths,hashes

def reject_reference(path,blocked):
    paths,hashes=blocked
    error='原曲・分離したパートは音源に登録できません。ご自身の単音を選んでください。'
    must(path.resolve() not in paths and not re.fullmatch(r'notes-\d+\.wav',path.name,re.I),error)
    sizes=[p for p in paths if p.is_file() and p.stat().st_size==path.stat().st_size]
    if sizes or hashes:
        digest=equipment.digest(path)
        must(digest not in hashes and not any(equipment.digest(p)==digest for p in sizes),error)

def process(op,x):
    if op in ('sampler','make-tone'):
        must(x.get('confirm') is True)
        p=validate(x['doc'])
        if op=='sampler':
            return dict(key=sampler(x),**studio.inventory())
        t=next((t for t in p['tracks'] if t['id']==x['track']),None)
        must(t and t.get('sourceRole') not in ('stem','vocal'),'分離したパートは再合成できません。')
        blocked=references(p)
        for c in t.get('clips',[]):
            reject_reference(media(p['id'],c['src']),blocked)
        return dict(key=synthesize(x),**studio.inventory())
    if op=='timbre':
        y=extract(x)
        return match(y,drum=bool(x.get('drum')))
    must(op in ('preview-source','preview-tone'))
    if op=='preview-source':audio=extract(x)[:F*3]
    else:
        k=x['key']
        must(k in studio.inventory()['voices'])
        t=track('試聴',0,k)
        t.update(expressive=True,notes=[[0,1.3,int(x['pitch']),92,0]],eq=x.get('eq',[0,0,0]))
        p=create('試聴');p['tracks']=[t]
        with engine.Mixer(validate(p)) as m:audio=m.render(0,F)[0]
    import output_win,time
    sink=output_win.Output()
    try:
        peak=float(np.max(abs(audio)))
        must(peak>.000001,'この音域のサンプルがありません。試聴キーを変えてください。')
        audio*=min(.32/peak,.067/max(1.e-6,float(np.sqrt(np.mean(audio*audio)))))
        time.sleep(output_win.write_preview(sink,np.ascontiguousarray(audio,dtype='f'))/F+.015)
    finally:sink.close()
    return {}
