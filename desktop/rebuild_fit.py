"""Select an installed instrument and fit editable controls, never store the guide audio."""
from contextlib import ExitStack

import numpy as np
import engine
import equipment
import library as lib
from library import F
from desktop import rebuild_compare as meter

# Built-in desks only. Never auto-start a user plugin to audition a guide.
FAMILIES = {
    0: ('rockkit','clubkit','bank_drum','kit'),
    1: ('finger','pickbass','sub','bass','vc'),
    2: ('viola','vln','vc','reed','flute','pno','wire_clean','horn','vshort'),
    4: ('wire_clean','wire_amp','clean','distgtr','mute','steel','vshort','ep'),
    5: ('pno','ep','hps','bank_harpsichord','harp','steel','vshort','vln'),
}


def envelope(audio):
    # 10 Hz, suitable as an editable MIDI expression lane.
    return np.array([np.sqrt(np.mean(audio[a:a+F//10]**2,dtype='float64'))
                     for a in range(0,len(audio),F//10)])


def windows(levels, frames):
    if frames<=12*F:
        return [(0,frames)]
    result=[]
    for section in np.array_split(np.arange(len(levels)),3):
        peak=section[levels[section].argmax()]*int(F//10)
        start=max(0,min(peak-2*F,frames-4*F))
        result.append((start,start+4*F))
    return result


def perform(p, lines, spans, job, db):
    out=np.zeros((sum(b-a for a,b in spans),2),'f')
    tm=lib.Tempo(p)
    with ExitStack() as stack:
        for line in lines:
            strip=engine.Strip(p,line,tm,db)
            stack.callback(strip.close)
            head=0
            for a,b in spans:
                for at in range(a,b,8192):
                    job.check()
                    n=min(b-at,8192)
                    out[head:head+n]+=strip.render(at,n)
                    head+=n
    return out


def band_eq(bands):
    # Reduce broad colour error only. The full score is measured again after EQ.
    offsets=[]
    for a,b in [(0,310),(310,3100),(3100,22000)]:
        differences=[v['deltaDb'] for v in bands if a<=v['hz']<b]
        offsets.append(round(float(np.clip(-np.median(differences),-10,10)),1) if differences else 0.)
    return offsets


def fit(p, lines, ref, part, report, available, job):
    tm=lib.Tempo(p)
    levels=envelope(ref)
    spans=windows(levels,len(ref))
    target=np.concatenate([ref[a:b] for a,b in spans])
    db=equipment.devices()
    shortlist=list(dict.fromkeys((report['voice'],)+FAMILIES[part]))
    choices=[]
    for voice in shortlist:
        if voice not in available or (voice in db and db[voice]['format'] not in ('sample','sfz')):
            continue
        job.check()
        def evaluate(eq):
            rows=[dict(t,voice=voice,eq=eq,vol=0) for t in lines]
            aud=perform(p,rows,spans,job,db)
            result=meter.compare(target,aud)
            if result['timbreMeanDb'] is not None:
                shape=result['envelopeCorrelation'] or 0.
                cost=result['timbreMeanDb']+6*max(0,.7-shape)+.025*sum(map(abs,eq))
                choices.append((cost,voice,eq,shape))
            return result
        result=evaluate([0,0,0])
        if result['bands'] and result['timbreMeanDb']>3:
            evaluate(band_eq(result['bands']))
    if not choices:
        return
    _,voice,eq,shape=min(choices)
    for t in lines:
        t.update(voice=voice,eq=eq,vol=0)
    # Estimate relative dynamics per 100 ms, never copy phase, waveform or pitches.
    raw=perform(p,lines,[(0,len(ref))],job,db)
    dry=envelope(raw)
    floor=max(1e-8,levels.max()*.008)
    factor=np.sqrt(np.mean(dry**2))/max(1e-8,np.sqrt(np.mean(levels**2)))
    ratio=(levels+floor)/(dry/max(1e-8,factor)+floor)
    def curve(control):
        return [[round(tm.beat((i+.5)*.1),8),int(v)] for i,v in enumerate(control)]
    # Verify the dynamics on a second render and keep only improvements.
    before=float(np.corrcoef(levels,dry)[0,1]) if min(levels.std(),dry.std())>0 else 0
    if before<.92:
        values=np.clip(np.round(80*ratio**.88),16,127)
        for t in lines:t['cc']={'11':curve(values)}
        del raw
        raw=perform(p,lines,[(0,len(ref))],job,db)
        wet=envelope(raw)
        after=float(np.corrcoef(levels,wet)[0,1]) if min(levels.std(),wet.std())>0 else 0
        if after>before+.01:
            dry=wet
        else:
            for t in lines:t.pop('cc',None)
    # Narrow residuals need more than the three broad shelves. Test a fixed
    # graphic EQ on the actual rendered signal. A rejected trial changes nothing.
    if np.sqrt(np.mean(dry**2))>1e-9:
        import rack
        from scipy import signal
        if not lines[0].get('cc') and before<.92:
            raw=perform(p,lines,[(0,len(ref))],job,db)
        reference=meter._spectrum(ref,F)
        bands=meter._bands(reference,meter._spectrum(raw,F))
        def error(rows):return np.mean([abs(r['deltaDb']) for r in rows]) if rows else 100.
        best=error(bands)
        trial={}
        for _ in range(2):
            if best<=4:break
            job.check()
            for row in bands:
                if row['hz'] not in equipment.CENTRES:continue
                key='band'+str(equipment.CENTRES.index(row['hz']))
                trial[key]=round(float(np.clip(trial.get(key,0)-row['deltaDb']*.62,-18,12)),1)
            sos=rack.graphic(trial)
            state=np.zeros((len(sos),2,2))
            processed=np.empty_like(raw)
            for i in range(0,len(raw),F*2):
                job.check()
                processed[i:i+F*2],state=signal.sosfilt(sos,raw[i:i+F*2],axis=0,zi=state)
            updated=meter._bands(reference,meter._spectrum(processed,F))
            wet=envelope(processed)
            if error(updated)+.2>=best:break
            if min(wet.std(),dry.std(),levels.std())>0 and np.corrcoef(wet,levels)[0,1]<np.corrcoef(dry,levels)[0,1]-.035:break
            bands=updated
            best=error(bands)
            dry=wet
            for t in lines:t['fx']=[dict(device='graphic',params=trial.copy())]
    gain=20*np.log10(max(1e-9,np.linalg.norm(levels))/max(1e-9,np.linalg.norm(dry)))
    # Faint residues cannot acquire a positive gain even on a sparse estimated score.
    weak=np.sqrt(np.mean(levels**2))<.002
    volume=round(float(np.clip(gain,-72,0 if weak else 12)),2)
    for t in lines:t['vol']=volume
    report.update(fitted=True,voice=voice,eq=eq,volume=volume,weak=bool(weak),trials=len(choices),
                  expressionPoints=len(lines[0].get('cc',{}).get('11',[])))
