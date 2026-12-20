"""Create a review bundle in a user-armed location. Never save over the current song."""
from pathlib import Path
from copy import deepcopy
import time
import tempfile
import math
import numpy as np
import soundfile as sf
from scipy import signal
from library import F, Tempo, must, uid, write_notes
from desktop import songfile
from desktop.mcp_edit import playback_devices
from engine import Mixer

def segments(doc,spec):
    must(type(spec) is list and 1<=len(spec)<=8)
    tm=Tempo(doc)
    rows=[]
    for r in spec:
        must(type(r) is dict and set(r)=={'start','end'})
        l,h=r['start'],r['end']
        must(all(type(v) in (int,float) for v in (l,h)) and 0<=l<h<=1.e6)
        a,b=[round(tm.sec(t)*F) for t in (l,h)]
        must(F*.2<=b-a<=30*F)
        rows.append((a,b))
    must(sum(b-a for a,b in rows)<=60*F)
    return rows

def weighting():
    # BS.1770 prefilter and RLB high pass, computed at the engine sample rate.
    k=math.tan(math.pi*1681.974450955533/F)
    h=10**(3.999843853973347/20)
    b=h**.4996667741545416
    x=k/.7071752369554196
    d=1+x+k*k
    first=[(h+b*x+k*k)/d,2*(k*k-h)/d,(h-b*x+k*k)/d,1,2*(k*k-1)/d,(1-x+k*k)/d]
    k=math.tan(math.pi*38.13547087602444/F)
    x=k/.5003270373238773
    d=1+x+k*k
    return np.asarray([first,[1.,-2.,1.,1.,2*(k*k-1)/d,(1-x+k*k)/d]])

def meter(wav):
    sos=weighting()
    zi=np.zeros((2,2,2))
    cells=[]
    peak=true=0.
    last=np.zeros((64,2),'f')
    with sf.SoundFile(wav) as f:
        while f.tell()<len(f):
            x=f.read(4*F,dtype='float32')
            peak=max(peak,float(abs(x).max()))
            hi=signal.resample_poly(np.vstack([last,x]),4,1,axis=0,window=('kaiser',9))
            true=max(true,float(abs(hi[64:None if f.tell()==len(f) else -64]).max()))
            last=x[-64:]
            y,zi=signal.sosfilt(sos,x,axis=0,zi=zi)
            hop=F//10
            cells.extend((y[:len(y)//hop*hop].reshape(-1,hop,2)**2).sum(2).mean(1))
    def db(x):return round(20*math.log10(max(x,1.e-8)),3)
    def loud(x):return -.691+10*np.log10(np.maximum(x,1.e-16))
    v=np.convolve(cells,np.full(4,.25),'valid') if len(cells)>=4 else np.asarray(cells)
    v=v[loud(v)>-70]
    if len(v):v=v[v>np.mean(v)*.1]
    return dict(lufs=round(float(loud(np.mean(v))),3) if len(v) else None,
                peakDb=db(peak),truePeak4xDb=db(max(peak,true)))

def render(doc,wav,limit=None):
    with Mixer(doc,devices=playback_devices(doc)) as m:
        frames=round(F*m.end)
        if limit is not None:frames=min(limit,frames)
        must(0<frames<=F*1800)
        with sf.SoundFile(wav,'x',F,2,subtype='PCM_24',format='WAV') as dst:
            for offset in range(0,frames,F*2):
                block=m.render(offset,min(F*2,frames-offset))[0]
                must(np.isfinite(block).all() and np.max(abs(block))<1.)
                dst.write(block)
    return frames

def pair(original,current,name,rows,oldrows):
    starts=[]
    with sf.SoundFile(name,'x',F,2,subtype='PCM_24',format='WAV') as dst:
        for i,((a,b),(c,d)) in enumerate(zip(rows,oldrows)):
            if i:dst.write(np.zeros((F,2),'f'))
            times=[]
            for file,start,end in [(original,c,d),(current,a,b)]:
                if times:dst.write(np.zeros((round(.75*F),2),'f'))
                times.append(round(dst.tell()/F,4))
                with sf.SoundFile(file) as f:
                    must(0<=start<len(f))
                    f.seek(start)
                    x=f.read(end-start,dtype='float32',fill_value=0)
                n=min(round(F*.09),len(x)//4)
                ramp=np.sin(np.linspace(0,np.pi/2,n))[:,None]**2
                x[:n]*=ramp
                x[-n:]*=ramp[::-1]
                dst.write(x)
            starts.append(dict(before=times[0],after=times[1]))
        return starts

def prepare(files,x):
    with files.lock:
        doc=deepcopy(x['doc'])
        must(files.song and files.song.doc['id']==doc['id'] and files.original)
        old=deepcopy(files.original)
        songfile.validate(doc,files.song.root)
        dest=songfile.local(Path(x['destination']))
        must(dest.suffix.lower()=='.fuga' and dest.parent.is_dir() and not dest.is_relative_to(files.cache))
        rows,oldrows=segments(doc,x['sections']),segments(old,x['sections'])
        outs=[dest,dest.with_suffix('.wav'),dest.with_name(dest.stem+'（聴き比べ）.wav')]
        must(not any(p.exists() for p in outs+ [p.with_suffix('.m4a') for p in outs[1:]]))
        doc.update(updated=round(time.time()*1000),rev=doc.get('rev',0)+1)
        with tempfile.TemporaryDirectory(dir=dest.parent,prefix='.review-') as temp:
            directory=Path(temp)
            copy,wav,ab=[directory/p.name for p in outs]
            before=directory/(uid()+'.wav')
            active=files.song
            current=active.doc
            try:
                active.doc=doc
                write_notes(doc)
                modes={k:'packed' for k,v in active._assets().items() if v[1]!='derived'}
                active.save(copy,copy=True,backups=0,modes=modes)
            finally:
                active.doc=current
            render(old,before,max(b for a,b in oldrows))
            # The preview is the actual saved copy, opened afresh with the normal engine.
            with songfile.open_song(copy,work=directory) as check,check.workspace():
                must(not check.missing and not check.pending and not check.warnings and check.doc==doc)
                count=render(check.doc,wav)
            starts=pair(before,wav,ab,rows,oldrows)
            stats=meter(wav)
            must(stats['truePeak4xDb']<0,'出力のピークを下げてください。')
            for p,target in zip((copy,wav,ab),outs):
                must(not target.exists())
                p.rename(target)
        return dict(frames=count,measurements=stats,comparison=starts,reopened=True)
