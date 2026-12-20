"""Editing using only the active project's tracks and user-armed material slots."""
from pathlib import Path
import hashlib
import time
import numpy as np
from scipy import signal
import soundfile as sf
import library as lib
import engine
from desktop import songfile, soundlab, actions
from desktop.mcp_read import require
F=lib.F

def supplied(slots,kind):
    require(type(slots.get(kind)) is str and slots[kind], 'この画面の「素材と書き出し」で素材を指定してください。')
    p=songfile.local(Path(slots[kind]))
    require(p.is_file() and p.suffix.lower() in songfile.arc.AUDIO and p.stat().st_size<=550000000)
    return p

def instrument(doc,t,args,slots):
    """Sample one strike of a supplied isolated instrument, never a song reference."""
    require(t['mode']=='midi' and not t.get('drum'),'旋律のMIDIパートを選んでください。')
    require(lib.number(args['seconds'],0,3600) and lib.number(args['hz'],30,4000))
    raw=supplied(slots,'strike')
    soundlab.reject_reference(raw,soundlab.references(doc))
    with sf.SoundFile(raw) as f:
        require(f.channels in (1,2) and 16000<=f.samplerate<=192000)
        i=round(args['seconds']*f.samplerate)
        require(i+f.samplerate*.24<len(f))
        f.seek(i)
        x=f.read(round(1.5*f.samplerate),always_2d=True,dtype='float32').mean(1)
        if f.samplerate!=F:x=signal.resample_poly(x,F,f.samplerate)
    peak=max(abs(x))
    require(np.isfinite(x).all() and peak>.0001)
    src='audio/hit-'+hashlib.sha256(x.tobytes()).hexdigest()[:26]+'.flac'
    path=lib.media(doc['id'],src)
    if not path.exists():
        with sf.SoundFile(path,'x',F,1,subtype='PCM_24',format='FLAC') as out:
            out.write(x*(.93/peak))
    actions.voice(t,'bronze')
    t.update(mallet=src,strikeHz=args['hz'])
    return dict(seconds=len(x)/F,sourceHz=args['hz'],instrument='bronze')

def subtract(doc,t,args,slots):
    """Phase-cancel an aligned, gain-matched stem. Never approximate a missing stem."""
    from desktop.mcp_edit import playback_devices,track_by_id
    require(t['mode']=='audio' and len(t['clips'])==1,'差し引き先には連続した合奏クリップを1個選んでください。')
    clip=t['clips'][0]
    require(clip['at']==0 and clip['start']==0 and not clip.get('reverse'))
    beat=args['beat']
    require(lib.number(beat,0,1.e6) and lib.number(args.get('gain',0),-48,12))
    tm=lib.Tempo(doc)
    start=round(F*tm.sec(beat))
    ref=args.get('reference')
    if ref is not None:
        require(type(ref) is int and 0<=ref<len(doc.get('references',[])))
        r=doc['references'][ref]
        require('stemIndex' not in r and r.get('scale',1)==1)
    source=lib.media(doc['id'],clip['src'] if ref is None else r['src'])
    mult=10**(args.get('gain',0)/20)
    prev=lib.media(doc['id'],clip['src'])
    from contextlib import ExitStack
    src='audio/'+lib.uid()+'.flac'
    path=lib.media(doc['id'],src)
    power=before=error=dot=0.
    try:
        with ExitStack() as stack:
            def readfile(p):
                f=stack.enter_context(sf.SoundFile(p))
                require(f.samplerate==F and f.channels==2,'差し引き用の素材は44.1 kHz、ステレオで用意してください。')
                return f
            main=readfile(source)
            total=round(F*clip['len'])
            require(0<total<=1200*F and len(main)==total and start<total)
            earlier=readfile(prev) if ref is not None else None
            if 'part' in args:
                part=track_by_id(doc,args['part'])
                require(part!=t and not part.get('sourceRole') and beat==0)
                solo=dict(doc,tracks=[dict(part,mute=False,solo=False)],master=0,fx=[],references=[])
                mx=stack.enter_context(engine.Mixer(solo,devices=playback_devices(solo)))
                def read(offset,n):
                    return mx.strips[0].render(offset,n)
            else:
                stem=readfile(supplied(slots,'stem'))
                require(0<len(stem)<=total-start)
                def read(offset,n):
                    lead=min(n,max(0,start-offset))
                    y=np.zeros((n,2),'f')
                    if lead<n:y[lead:]=stem.read(n-lead,dtype='float32',fill_value=0)
                    return y
            out=stack.enter_context(sf.SoundFile(path,'x',samplerate=F,channels=2,format='FLAC',subtype='PCM_24'))
            for offset in range(0,total,F*4):
                x=main.read(min(total-offset,F*4),dtype='float32')
                y=read(offset,len(x))*mult
                z=x-y
                require(np.isfinite(z).all() and np.max(abs(z))<1,
                        '差分がクリップします。位相と開始位置を確認してください。')
                before+=float(np.sum(x*x,dtype='d'))
                power+=float(np.sum(y*y,dtype='d'))
                dot+=float(np.sum(x*y,dtype='d'))
                if earlier:
                    delta=z-earlier.read(len(z),dtype='float32')
                    error+=float(np.sum(delta*delta,dtype='d'))
                out.write(z)
            require(power>1.e-9 and before>power*.5 and dot>.50*power,
                    '指定した音が合奏と一致しません。単独録音と開始位置を確認してください。')
        # Repeat requests reuse the same file, including after undo.
        with path.open('rb') as stream:
            token=hashlib.file_digest(stream,'sha256').hexdigest()
        src='audio/diff-'+token[:26]+'.flac'
        target=lib.media(doc['id'],src)
        if target.exists():
            with target.open('rb') as f:require(hashlib.file_digest(f,'sha256').hexdigest()==token)
            path.unlink()
        else:path.rename(target)
        clip.update(src=src)
        return dict(frames=total,relativeDb=db(power/before),alignment=round(dot/power,5),
                    previousDeltaDb=db(error/(2*total)) if earlier else None)
    except Exception:
        path.unlink(missing_ok=True)
        raise

def db(power):
    return round(float(10*np.log10(max(power,1.e-16))),3)

def attacks(doc,args,deadline):
    """Simultaneous track and accompaniment, excluding master bus processing."""
    from desktop.mcp_edit import playback_devices,track_by_id
    row=track_by_id(doc,args['track'])
    a,b=args['start'],args['end']
    require(lib.number(a,0,1.e6) and lib.number(b,a,1.e6) and b>a)
    tm=lib.Tempo(doc)
    require(tm.sec(b)-tm.sec(a)<=60)
    times=sorted({n[0] for n in row['notes'] if a<=n[0]<b} if row['mode']=='midi' else
                 {c['at'] for c in row['clips'] if a<=c['at']<b})
    require(0<len(times)<=32,'打点が1～32個入る範囲を選んでください。')
    require(not row['mute'] and (row['solo'] or not any(t['solo'] for t in doc['tracks'])),
            '再生中に聴こえるパートを指定してください。')
    rows=[]
    high=signal.butter(3,[1950,4980],fs=F,btype='bandpass',output='sos')
    with engine.Mixer(doc,devices=playback_devices(doc)) as mix:
        # Render forward so inserts see continuous state. Never return media to the peer.
        first=round(tm.sec(times[0])*F)
        offset=max(0,first-F)
        size=round(tm.sec(times[-1])*F)+F-offset
        isolated=np.zeros((size,2),'f')
        bed=np.zeros_like(isolated)
        for i in range(0,size,F):
            require(time.monotonic()<deadline,'測る範囲を短くしてください。')
            for s in mix.strips:
                v=isolated if s.track['id']==row['id'] else bed
                v[i:i+F]+=s.render(offset+i,min(F,size-i))
        def power(x):return float(np.mean(x*x,dtype='d'))
        for beat in times:
            i=round(tm.sec(beat)*F)-offset
            def margin(start,end,filt=None):
                y,x=(ch[i+round(start*F):i+round(end*F)] for ch in (isolated,bed))
                if filt is not None:y,x=(signal.sosfilt(filt,v,axis=0) for v in (y,x))
                return round(db(power(y))-db(power(x)),2)
            rows.append(dict(beat=beat,seconds=round(tm.sec(beat),4),attackDb=margin(0,.26),
                             edgeDb=margin(0,.26,high),ringDb=margin(.52,.97),
                             peakDb=db(float(abs(isolated[i:i+F]+bed[i:i+F]).max())**2)))
    return dict(events=rows,unit='dB relative to other tracks, peak dBFS before master')
