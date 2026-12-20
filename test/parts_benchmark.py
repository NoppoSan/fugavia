"""Compare an unregistered synthesized bass after actual separation, using MCP operations."""
import tempfile
from pathlib import Path
from unittest.mock import patch
import time
from mcp_skill_benchmark import Bench, bench, lib
import numpy as np
import soundfile as sf
from desktop import neural, rebuild_compare as rc


def source():
    # Custom inharmonic partials with velocity-dependent pluck and pitch fall.
    p, parts=bench.fixture()
    size=round(16*lib.F*60/144)
    tm=lib.Tempo(p)
    y=np.zeros((size,2),'f')
    for beat,duration,k,v,_ in parts[1]['notes']:
        if beat>=16:break
        at=round(tm.sec(beat)*lib.F)
        d=duration*60/144
        t=np.arange(min(size-at,round((d+.12)*lib.F)))/lib.F
        f=440*2**((k-69)/12)
        phi=2*np.pi*f*(t+.00035*(1-np.exp(-45*t)))
        gain=.093*(v/100)**1.35*np.minimum(t/.005,1)*np.exp(-1.95*t-28*np.maximum(0,t-d))
        signal=sum(a*np.sin(phi*h*(1+.000007*h*h)+.05*h)*np.exp(-.19*t*h)
                   for h,a in enumerate([1,.385,.18,.115,.071,.014,.009],1))
        y[at:at+len(t)]+=(gain*signal)[:,None]
    y+=.47*rc.render(p,[parts[0],parts[2]],size)
    return y


def task(folder):
    with patch.object(lib,'PROJECTS',folder/'work'):
        p,parts=bench.fixture()
        t=parts[1]
        t.update(sourceRole='notes',stemIndex=1,voice='pickbass',vol=-16,expressive=False)
        t['notes']=[[a,d,k,v+8,c] for a,d,k,v,c in t['notes'] if a<16]
        p['tracks']=[t]
        lib.save(p,first=True)
        ref=lib.media(p['id'],'audio/target.flac')
        split=neural.split(source(),bench.Request())
        sf.write(ref,split[1],lib.F,subtype='PCM_24')
        p['references']=[dict(name='Bass',kind='reference',stemIndex=1,src='audio/target.flac',len=len(split[1])/lib.F)]
        yield p,ref


def run(output=None):
    with tempfile.TemporaryDirectory() as root:
        for p,ref in task(Path(root).resolve()):
            if output:
                import shutil
                shutil.copyfile(ref,output)
            b=Bench(p,None,16)
            start=time.monotonic()
            tid=p['tracks'][0]['id']
            def measure():
                row=b.call('compare_parts',start=0,end=16,stem=1)['parts'][0]
                vals=[row[k] for k in ('levelDb','envelopeCorrelation','timbreMeanDb')]
                print([round(v,4) for v in vals])
                return vals
            b.call('get_project')
            b.call('list_instruments')
            measure()
            b.call('set_track',track=tid,instrument='finger')
            gain,_,_=measure()
            b.call('set_track',track=tid,volume=max(-72,min(18,-16-gain)))
            level,corr,tone=measure()
            print('calls',len(b.sizes),'seconds',round(time.monotonic()-start,3),
                  'misses',[k for k,bad in [('level',abs(level)>3),('shape',corr<.5),('tone',tone>8)] if bad])


if __name__=='__main__':
    run()
