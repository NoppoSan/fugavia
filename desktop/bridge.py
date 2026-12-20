"""Private stdio worker for the WPF desktop. No webserver or network listener."""
import sys,os,json,threading,base64,time,traceback
from pathlib import Path
from contextlib import ExitStack
HERE=Path(__file__).resolve().parent
sys.path[:0]=[str(HERE.parent),str(HERE)]
os.chdir(HERE.parent)
os.environ['OPENBLAS_NUM_THREADS']='1'
from library import *
import studio,engine,equipment,output_win,actions
from concurrent.futures import ThreadPoolExecutor
from recorder import Recording,inputs
from desktop.requests_win import Request
out=sys.stdout.buffer
sys.stdout=sys.stderr
lock=threading.Lock()
stopper=threading.Event()
pool=ThreadPoolExecutor(3,thread_name_prefix='desktop')
peaks=ThreadPoolExecutor(2,thread_name_prefix='peaks')
recording=None
def emit(**d):
    data=dump(d)+b'\n'
    with lock:out.write(data);out.flush()
class Playback(threading.Event):
    def __init__(self,x):
        super().__init__()
        self.serial=x['serial']
        self.side=bool(x.get('side'))
    def switch(self,x):
        if x['serial']==self.serial and not self.is_set():self.side=bool(x['side'])

class Pair:
    """Two synchronized renders, one transport. Read the switch at the output boundary."""
    fade=round(.008*F)
    def __init__(self,source,proposal,control):
        self.sides=(source,proposal)
        self.control=control
        self.gain=float(control.side)
    def render(self,start,count,stop):
        blocks=[]
        for mixer in self.sides:
            if stop.is_set():return
            blocks.append(mixer.render(start,count))
        for i in range(0,count,1024):
            if stop.is_set():return
            a,b=(data[i:i+1024] for data,_ in blocks)
            goal=float(self.control.side)
            if self.gain==goal:y=b if goal else a
            else:
                ramp=np.arange(1,len(a)+1,dtype=np.float32)[:,None]/self.fade
                ramp=np.minimum(goal,self.gain+ramp) if goal else np.maximum(goal,self.gain-ramp)
                y=a+(b-a)*ramp
                self.gain=float(ramp[-1,0])
            yield start+i,y,blocks[int(goal)][1]

def run_play(x,stop):
    ident=x['serial']
    try:
        p=validate(x['doc'])
        with ExitStack() as stack:
            checked=None
            if 'mcpEnd' in x:
                from desktop.mcp_edit import playback_devices
                checked=playback_devices(p)
            m=stack.enter_context(engine.Mixer(p,x.get('reference',-1),x.get('click',False),devices=checked))
            pair=None
            if 'proposal' in x:
                q=validate(x['proposal'])
                must(p['tempo']==q['tempo'] and p['meter']==q['meter'] and p['id']==q['id'],'同じ曲・テンポ・拍子で比較してください')
                other=playback_devices(q) if 'mcpEnd' in x else None
                alt=stack.enter_context(engine.Mixer(q,-1,x.get('click',False),devices=other))
                pair=Pair(m,alt,stop)
            a=round(m.tm.sec(x['a'])*F);b=round(m.tm.sec(x['b'])*F)
            loop=x.get('loop') and b-a>64
            start=a if loop else 0;end=b if loop else round(m.end*F)
            pos=round(m.tm.sec(x['at'])*F)
            if pair and not loop:end=round(max(m.end,alt.end)*F)
            if 'mcpEnd' in x:
                end=min(end,round(m.tm.sec(x['mcpEnd'])*F))
                must(0<=pos<end,'再生できる区間を選んでください。')
            if pos>=end or pos<start:pos=start
            must(end>start,'再生できる素材がありません')
            if stop.is_set():return
            for mix in ([m,alt] if pair else [m]):
                from desktop.live_voice import prime
                prime(mix.strips,pos,end,stop)
                for strip in mix.strips:
                    if strip.bronze:
                        # Generate resonances ahead of the audio callback, not on a downbeat.
                        if stop.is_set():return
                        strip.preload(pos,end,stop)
            m.output=output_win.Output()
            while not stop.is_set():
                if pos>=end:
                    if loop:pos=start
                    else:
                        stop.wait(queued/F+.035);break
                n=min(5954,end-pos)
                parts=pair.render(pos,n,stop) if pair else [(pos,*m.render(pos,n))]
                for at,data,levels in parts:
                    if stop.is_set():return
                    size=len(data)
                    target=1024 if pair else 5954
                    repeat=math.ceil(target/size) if loop and at==start and size==end-start and size<target else 1
                    queued=m.output.write(data,repeat)
                    now=at+size*repeat-queued
                    if loop:now=start+(now-start)%(end-start)
                    emit(event='meter',serial=ident,beat=m.tm.beat(max(0,now)/F),peak=float(np.max(abs(data))),levels=levels)
                pos+=n
    except Exception as exc:
        if not stop.is_set():emit(event='fault',serial=ident,error=str(exc)[:300])
    finally:
        if not stop.is_set():emit(event='done',serial=ident)
def audition(x):
    y=engine.piano_note(x['v'],x['n'],.38,x.get('params',{}))
    sink=output_win.Output()
    try:q=sink.write(y);time.sleep(q/F+.02)
    finally:sink.close()
files=qa_home=check_home=None
warm_stop=threading.Event()
def warm_score(doc):
    global warm_stop
    warm_stop.set()
    cancel=warm_stop=threading.Event()
    if not any(t.get('voice')=='live_bourdon' for t in doc.get('tracks',())):return
    def prepare():
        try:
            from desktop.live_voice import warm_resonators
            warm_resonators(doc,cancel)
        except Exception:
            # Opening remains usable. A playback miss goes through normal
            # synthesis where the transport can report a missing device.
            traceback.print_exc()
    threading.Thread(target=prepare,name='instrument-warmup',daemon=True).start()

def cmd(key,x):
    global stopper,recording,files,qa_home,check_home
    if key=='check-workspace':
        import library,tempfile
        must(files is None and check_home is None)
        check_home=tempfile.TemporaryDirectory()
        library.PROJECTS=Path(check_home.name).resolve()
        equipment.ROOT=library.PROJECTS/'qa-devices'
        equipment.ROOT.mkdir()
        return dict(ok=True)
    if key.startswith('file-'):
        from desktop import song_session
        if key=='file-check':return song_session.self_check()
        if key in ('file-fixture','file-isolated'):
            if key=='file-isolated':must(files is None)
            import tempfile
            qa_home=tempfile.TemporaryDirectory()
            files=song_session.WindowsFiles(Path(qa_home.name).resolve())
            return dict(path=str(files.home/'Fixture.fuga'))
        if files is None:files=song_session.WindowsFiles()
        result=files.apply(key,x)
        if key in ('file-open','file-restore','file-new') and not qa_home:
            warm_score(result.get('doc',{}))
        return result
    if files and files.pending is not None and key in ('import','new-midi','record-stop','rebuild','export','freeze','sampler','pack-import','make-tone'):
        files.materialize()
    if key=='review-copy':
        from desktop import review
        return review.prepare(files,x)
    if key=='mcp-read':
        from desktop.mcp_read import query, session
        if 'state' in x:
            x['state']['original']=files.baseline(x['state']['doc']) if files else None
        return query(x, session)
    if key=='history-restore':
        from desktop.mcp_history import reverse
        return reverse(x['doc'],x['inverse'])
    if key in ('studio-edit','studio-audio','studio-preview'):
        from desktop import mcp_studio
        if key=='studio-edit':
            if files and files.pending is not None:files.materialize()
            return mcp_studio.prepare(x)
        if key=='studio-audio':return mcp_studio.audio_check(x)
        return mcp_studio.preview(x)
    if key=='export' and x.get('studio'):
        from desktop import mcp_studio
        if x['kind']=='mid' and x.get('region'):
            x['doc']=mcp_studio.midi_region(x['doc'],*x.pop('region'))
        if x['kind']!='mid':mcp_studio.audio_check(x)
    if key=='mcp-prepare':
        from desktop.mcp_edit import prepare
        return prepare(x)
    if key=='studio-saved':
        from desktop.song_session import stamp
        must(files and files.song and files.song.path and stamp(files.song.path)==files.version)
        saved=files.baseline(x['doc'])
        must(saved is not None)
        return dict(original=saved)
    if key=='mcp-original':
        must(files and x['action'] in ('load','keep'))
        keep=x['action']=='keep'
        original=files.baseline(x['doc'],keep)
        return dict(kept=original is not None) if keep else dict(original=original)
    if key=='monitor':
        from desktop import live
        return live.command(x)
    if key=='init':
        d=studio.routes('init',{})
        d['paletteReady']=engine.palette.ready(engine.BANK,engine.LAYERS)
        return d
    if key=='inventory':
        from desktop.orchestra import profiles
        profiles.available.cache_clear()
        return studio.inventory()
    if key=='rebuild':
        from desktop.rebuild import build
        return build(x)
    if key=='rebuild-info':
        from desktop.rebuild_legacy import unused_bytes
        return dict(unused=unused_bytes(validate(x['doc'])))
    if key=='rebuild-compare':
        from desktop.rebuild_compare import compare_project
        return dict(parts=compare_project(x['doc'],job=x.get('_job')))
    if key=='pack-import':
        from desktop import instrument_packs
        must(x.get('confirm') is True)
        try:
            key=instrument_packs.install(x['folder'],x['name'],validate(x['doc']))
        except instrument_packs.PackError as error:
            return dict(rejected=str(error))
        return dict(key=key,**studio.inventory())
    if key in ('sampler','make-tone','timbre','preview-tone','preview-source'):
        from desktop import soundlab
        return soundlab.process(key,x)
    if key=='lane-peaks':
        from desktop import lane_wave
        transport=stopper
        return lane_wave.peaks(x,lambda: recording is not None or stopper is not transport)
    if key=='peaks':
        d=studio.routes('peaks',x)
        with sf.SoundFile(media(x['id'],x['src']))as f:duration=len(f)/f.samplerate
        return dict(data=base64.b64encode(d).decode('ascii'),seconds=duration)
    if key=='play':
        warm_stop.set()
        stopper.set();stopper=Playback(x)
        threading.Thread(target=run_play,args=(x,stopper),daemon=True).start();return {}
    if key=='compare':
        if isinstance(stopper,Playback):stopper.switch(x)
        return {}
    if key=='stop':stopper.set();return {}
    if key=='note':
        audition(x)
        return {}
    if key=='record-inputs':return dict(devices=inputs())
    if key=='record':
        must(recording is None,'録音中です')
        recording=Recording(x.get('index',-1),x.get('channels',1),x.get('name'));return {}
    if key=='record-stop':
        r,recording=recording,None
        must(r is not None,'録音されていません')
        return ingest(x['id'],'録音 '+stamp()+'.wav',r.finish(),True)
    if key=='record-discard':
        if recording:recording.finish()
        recording=None;return {}
    if key=='import':
        path=Path(x['path']);must(path.is_file() and 0<path.stat().st_size<=550000000,'ファイルは550 MB以内で指定してください')
        return ingest(x['id'],x.get('name') or path.name,path.read_bytes())
    if key=='analyze':return actions.analysis(x)
    if key=='catalogue':return actions.catalogue(x)
    if key in ('palette-plan','palette-install'):
        from desktop import banks
        source=x.get('source')
        must(source in ('palette','studio'))
        if key=='palette-plan':
            return engine.palette.plan(banks.rows() if source=='studio' else engine.palette.manifest(APP))
        must(x.get('confirm') is True and x.get('_job') and type(x.get('digest')) is str,
             '音源の取得を確認してください')
        installer=banks if source=='studio' else engine.palette
        n=installer.install(x['_job'],expected=x['digest'])
        engine.LAYERS=engine.palette.available(engine.BANK)
        engine.sample.cache_clear()
        return dict(count=n,ready=engine.palette.ready(engine.BANK,engine.LAYERS),**studio.inventory())
    if key=='new-midi':
        from desktop import composition
        return composition.from_midi(x['path'])
    if key=='validate':validate(x['doc']);return {}
    must(key in ('load','save','new','fork','list','backup','files','reveal','scan','inspect','register','unregister','devices-dir','freeze','detect','export'),'未対応の操作です')
    return studio.routes(key,x)
jobs={}
jobs_lock=threading.Lock()
def answer(req,job=None):
    n=req['n']
    args=req.get('args',{})
    key=args.get('requestId')
    try:
        args.pop('_job',None)
        if job:
            job.check()
            args['_job']=job
        result=cmd(req['cmd'],args)
        if job:job.check()
        emit(n=n,result=result)
    except Exception as e:
        if not isinstance(e,ValueError):traceback.print_exc()
        emit(n=n,error=str(e)[:450] or '処理できませんでした')
    finally:
        if job:
            with jobs_lock:jobs.pop(key,None)

def dispatch(x):
    op=x['cmd']
    key=x.get('args',{}).get('requestId')
    if op=='cancel':
        with jobs_lock:job=jobs.get(key)
        if job:job.cancel()
        emit(n=x['n'],result={'found':job is not None})
    elif op in ('play','stop','compare','record','record-stop','record-discard','monitor'):answer(x)
    elif op in ('rebuild','rebuild-compare','export','palette-install') and key:
        job=Request(lambda stage:emit(event='phase',requestId=key,phase=stage))
        with jobs_lock:
            if key in jobs:
                emit(n=x['n'],error='同じ依頼を実行中です')
                return
            jobs[key]=job
        pool.submit(answer,x,job)
    else:(peaks if op in ('peaks','lane-peaks') else pool).submit(answer,x)

def cancel_all():
    with jobs_lock:active=list(jobs.values())
    for job in active:job.cancel()

def main():
    try:
        for msg in sys.stdin.buffer:
            x=json.loads(msg)
            if x['cmd']=='quit':break
            dispatch(x)
    finally:
        cancel_all()
    stopper.set()
    warm_stop.set()
    if 'desktop.live' in sys.modules:sys.modules['desktop.live'].command({'stop':True})
    if recording:
        try:recording.finish()
        except Exception:pass
    peaks.shutdown(wait=False,cancel_futures=True)
    pool.shutdown(wait=False,cancel_futures=True)
    equipment.close_all()
if __name__=='__main__':main()
