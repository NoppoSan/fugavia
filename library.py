"""Fugavia documents. A project owns copies of its media, never the user's import path."""
from pathlib import Path
from contextlib import contextmanager
from contextvars import ContextVar
import io,os,sys,time,datetime,json,uuid,hashlib,math,re,bisect,threading
APP=Path(__file__).resolve().parent
config=json.loads((APP/'runtime.local.json').read_text('utf-8-sig')) if (APP/'runtime.local.json').exists() else {}
if config.get('library'):
    libpath=APP/config['library']
    if libpath.is_dir():sys.path.append(str(libpath))
import numpy as np
import soundfile as sf
import mido
PROJECTS=APP/'projects'
F=44100
COLORS=['#68dfc8','#b2a1ff','#f4b477','#78b7ff','#f09bb7','#a8d787','#f4cd76','#82cded']
DIRS=['audio','midi','recordings','versions','exports','notes','cache']
LOCK=threading.RLock()
def must(ok,msg='プロジェクトの内容を確認してください'):
    if not ok:raise ValueError(msg)
def uid():return uuid.uuid4().hex[:14]
def slug(s):
    s=re.sub(r'[\x00-\x1f\\/:*?"<>|]','_',str(s)).strip(' .')[:60] or 'Untitled'
    if s.upper().split('.')[0] in ['AUX','CON','PRN','NUL']+['COM'+str(x)for x in range(1,10)]+['LPT'+str(x)for x in range(1,10)]:s='_'+s
    return s
def clean_id(s):
    must(isinstance(s,str) and re.fullmatch('[a-zA-Z0-9_-]{2,70}',s),'無効な識別子')
    return s
_workspace=ContextVar('song_workspace',default=None)

@contextmanager
def workspace(i,root):
    """Bind one document to private working media for this task only."""
    root=Path(root)
    must(root.is_absolute() and root.resolve()==root and root.is_dir())
    token=_workspace.set((clean_id(i),root))
    try:yield root
    finally:_workspace.reset(token)

def folder(i):
    bound=_workspace.get()
    if bound:
        ident,root=bound
        must(clean_id(i)==ident and root.resolve()==root)
        return root
    p=PROJECTS/clean_id(i)
    must(p.resolve()==p and p.parent==PROJECTS)
    return p
def inside(i,sub,name=None):
    p=folder(i)
    must(sub in DIRS)
    d=p/sub
    must(d.resolve()==d)
    if name is None:return d
    must(isinstance(name,str) and 0<len(name)<128 and name not in ('.','..') and not re.search(r'[\\/:*?"<>|\x00-\x1f]',name))
    dest=d/name
    must(dest.parent==d and dest.resolve()==dest)
    return dest
def media(i,src):
    sub,sep,file=src.partition('/')
    must(sub in ('audio','recordings','midi') and sep=='/')
    return inside(i,sub,file)
def stamp():return datetime.datetime.now().strftime('%Y%m%d-%H%M%S-%f')[:-3]
def atomic(file,data):
    bound=_workspace.get()
    must(file.resolve()==file and file.is_relative_to(bound[1] if bound else PROJECTS))
    tmp=file.with_name('.'+uid()+'.partial')
    with tmp.open('xb') as f:
        f.write(data);f.flush();os.fsync(f.fileno())
    tmp.replace(file)
def dump(data):return json.dumps(data,ensure_ascii=False,separators=(',',':'),allow_nan=False).encode()
def load(file):return json.loads(file.read_bytes().decode('utf-8-sig'))
def init(i):
    p=folder(i);p.mkdir(parents=True,exist_ok=True)
    for sub in DIRS:inside(i,sub).mkdir(exist_ok=True)
    return p
def current(i):return folder(i)/'project.json'
def read(i):
    p=current(i);must(p.resolve()==p and p.is_file(),'プロジェクトが見つかりません')
    from desktop.rebuild_legacy import upgrade
    return upgrade(load(p))
class Conflict(ValueError):pass
def save(p,checkpoint=False,first=False):
    with LOCK:
        i=p['id'];file=current(i)
        validate(p)
        if first:
            must(not file.exists(),'作成済みです')
            init(i)
        else:
            must(file.resolve()==file)
            old=load(file)
            if p.get('rev')!=old['rev']:raise Conflict('別の画面で更新されています。再読み込みする前に別名保存してください。')
        p['updated']=round(time.time()*1000);p['rev']=p.get('rev',0)+1
        data=dump(p);atomic(file,data)
        if checkpoint:
            atomic(inside(i,'versions',stamp()+'-'+str(p['rev'])+'.json'),data)
        try:write_notes(p)
        except (OSError,ValueError,TypeError,KeyError):pass
        return {'rev':p['rev'],'updated':p['updated']}
def write_notes(p):
    # Generated, local, plain-text companion. Never read back as project input.
    lines=[p['title'],datetime.datetime.fromtimestamp(p['updated']/1000).strftime('%Y-%m-%d %H:%M:%S')+'   v'+str(p['rev']),'/'.join(map(str,p['meter']))+'   '+str(round(p['tempo'][0][1],2))+' BPM','', '素材とトラック']
    for i,t in enumerate(p['tracks'],1):
        lines+=['',str(i).zfill(2)+'  '+t['name']+'    '+str(len(t['notes']))+' 音']
        if t.get('source'):lines.append('    '+t['source'])
        for src in sorted(set(c['src'] for c in t['clips'])):lines.append('    '+src)
    for log in p.get('log',[]):
        lines+=['',str(log.get('where','')),str(log.get('q','')),str(log.get('who',''))+'　'+str(log.get('a',''))]
    atomic(inside(p['id'],'notes','トラックと編集履歴_自動生成.txt'),('\n'.join(lines)+'\n').encode('utf-8-sig'))
def create(title,bpm=120,meter=(4,4),i=None):
    return {'id':i or uid(),'title':slug(title),'version':1,'tempo':[[0,float(bpm)]],'meter':list(meter),'master':0,'tracks':[],'markers':[],'log':[],'rev':0}
def summary(root=None):
    root=root or PROJECTS
    if not root.exists():return []
    result=[]
    for d in root.iterdir():
        if not d.is_dir() or not (d/'project.json').is_file():continue
        try:
            file=root/clean_id(d.name)/'project.json';must(file.resolve()==file)
            p=load(file)
            result.append({**{k:p.get(k)for k in ('title','id','updated','rev','collection')},'count':len(p['tracks'])})
        except (ValueError,OSError,KeyError):continue
    return sorted(result,key=lambda r:-r['updated'])
def track(name,color=0,voice='pno',src=None,dur=None):
    x={'id':uid(),'name':name[:62],'color':COLORS[color%len(COLORS)],'voice':voice,'mode':'audio' if src else 'midi',
       'vol':0,'pan':0,'mute':False,'solo':False,'clips':[],'notes':[],'zones':[],'offset':0,'eq':[0,0,0]}
    if src:x['clips'].append({'id':uid(),'src':src,'at':0,'start':0,'len':dur,'gain':0,'in':0,'out':0})
    return x
def number(n,low,high):return type(n) in (int,float) and math.isfinite(n) and low<=n<=high
def validate(p):
    from desktop.rebuild_legacy import upgrade
    upgrade(p)
    i=clean_id(p['id'])
    must(isinstance(p.get('title'),str) and 0<len(p['title'])<=100)
    must(len(p['tracks'])<=128,'トラック上限は128です')
    must(1<=len(p['tempo'])<=12000 and p['tempo'][0][0]==0)
    prev=-1
    for a,b in p['tempo']:
        must(number(a,0,1e6) and a>prev and number(b,5,900),'テンポの値を確認してください');prev=a
    n,d=p['meter'];must(isinstance(n,int) and 1<=n<=32 and d in [1,2,4,8,16,32])
    must(number(p.get('master',0),-72,18))
    must(number(p.get('scoreEnd',0),0,86400))
    from equipment import validate_racks
    validate_racks(p)
    ids=set();nn=0
    for t in p['tracks']:
        ident=clean_id(t['id']);must(ident not in ids);ids.add(ident)
        must(re.fullmatch('#[a-fA-F0-9]{6}',t['color']) and 0<len(t['name'])<=100)
        must(number(t['vol'],-72,18) and number(t['pan'],-1,1))
        must(t.get('mode') in ['audio','midi','linked','auto'])
        must(len(t.get('eq',[0,0,0]))==3 and all(number(x,-15,15)for x in t.get('eq',[])))
        for c in t['clips']:
            must(media(i,c['src']).suffix.lower() in ['.wav','.flac','.aif','.aiff','.mp3','.ogg'])
            must(number(c['at'],0,1e6) and number(c['len'],0.001,86400) and number(c['start'],0,86400))
            for f in ['in','out']:must(number(c.get(f,0),0,86400))
            must(number(c.get('gain',0),-96,36))
        if t.get('source'):must(media(i,t['source']).suffix.lower() in ('.mid','.midi'))
        for x in t['notes']:
            must(len(x)==5 and number(x[0],0,1e6) and number(x[1],.000001,1e5) and number(x[2],0,127) and number(x[3],1,127) and number(x[4],0,15),'音符の範囲が不正です')
        nn+=len(t['notes'])
        for k,pts in t.get('cc',{}).items():
            must(k in ('1','11','64') and len(pts)<=150000)
            for pos,value in pts:must(number(pos,0,1e6) and number(value,0,127))
        for a,b,g in t.get('automation',[]):must(number(a,0,1e6) and number(b,a,1e6) and number(g,-96,18))
        for a,b in t.get('zones',[]):must(number(a,0,1e6) and number(b,a,1e6))
    must(nn<=250000,'音符の上限は25万音です')
    if p.get('conductor'):must(media(i,p['conductor']).suffix.lower() in ['.mid','.midi'])
    for r in p.get('references',[]):must(number(r.get('scale',1),1,64) and media(i,r['src']).suffix in ['.wav','.flac','.mp3'])
    return p
class Tempo:
    def __init__(self,p):
        self.b=[];self.s=[];self.r=[]
        for b,bpm in p['tempo']:
            self.s.append(self.sec(b) if self.b else 0)
            self.b.append(b);self.r.append(60/bpm)
    def sec(self,b):
        i=max(0,bisect.bisect_right(self.b,b)-1)
        return self.s[i]+(b-self.b[i])*self.r[i]
    def beat(self,s):
        i=max(0,bisect.bisect_right(self.s,s)-1)
        return self.b[i]+(s-self.s[i])/self.r[i]
def duration(p):
    tempo=Tempo(p);end=p.get('scoreEnd',0)
    for t in p['tracks']:
        for c in t['clips']:end=max(end,tempo.sec(c['at'])+c['len'])
        for n in t['notes']:
            end=max(end,tempo.sec(n[0]+n[1])+(1.2 if t['mode']=='midi' else 0))
    return end
def guess(name,gm,channel):
    low=name.lower()
    from desktop.timbres import PROGRAMS, KITS, LABELS
    for key,caption in LABELS.items():
        if caption in name and (channel==9)==(key in KITS):return key
    if channel==9:return 'kit'
    if gm:
        for key,program in PROGRAMS.items():
            if gm==program:return key
    if gm==47 or 'ティンパニ' in name:return 'timp'
    for rx,v in [('stacc|spicc|short|刻み','vshort'),('timp','timp'),('pizz','pizz'),('hps|harpsichord','hps'),('harp|ハープ','harp'),('choir|sopra|alto|chor|chiaki|声','choir'),('bass|tuba|ベース','bass'),('viola|violin|vln|string|弦','vln'),('cello|vc|チェロ','vc'),('horn|trump|brass|bone|金管','horn'),('organ','organ'),('flute|oboe','flute'),('gtr|guitar','guitar'),('bell','bells')]:
        if re.search(rx,low):return v
    return ['pno','bells','organ','guitar','bass','vln','vln','horn','flute','flute','lead','pad','pad','harp','kit','pad'][min(15,int(gm)//8)]
def midi_read(i,src):
    return decode_midi(media(i,src).read_bytes())
def decode_midi(raw):
    must(raw[:4]==b'MThd' and len(raw)<16000000,'無効なMIDIです')
    for charset in ('utf-8','cp932','latin1'):
        try:
            m=mido.MidiFile(file=io.BytesIO(raw),charset=charset,clip=True)
            break
        except UnicodeError:continue
        except (OSError,EOFError,ValueError,IndexError,TypeError,OverflowError,KeyError) as exc:
            raise ValueError('MIDI ファイルが壊れているか、形式が不正です。') from None
    else:raise ValueError('MIDI の文字コードを読み取れません。')
    must(m.type in [0,1] and m.ticks_per_beat>0,'MIDI Type 0・1のPPQ形式に対応しています')
    return m
CONTROLS=(11,1,64)
def extract_cc(tr,ch,ppq):
    cc={str(k):[] for k in CONTROLS}
    clock=0
    for x in tr:
        clock+=x.time
        if x.type=='control_change' and x.channel==ch and x.control in CONTROLS:
            cc[str(x.control)].append([round(clock/ppq,8),x.value])
    return cc
def prepare(p):
    from desktop.rebuild_legacy import upgrade
    upgrade(p)
    files={}
    for t in p['tracks']:
        if not t.get('source') or 'cc' in t:continue
        src=t['source']
        if src not in files:files[src]=midi_read(p['id'],src)
        m=files[src];t['cc']=extract_cc(m.tracks[t['sourceIndex']],t['channel'],m.ticks_per_beat)
    return p
def midi_import(i,src):
    return midi_score(midi_read(i,src),src)
def midi_score(m,src):
    ppq=m.ticks_per_beat
    tempi={0:120};meter=None;tracks=[];markers=[]
    from collections import defaultdict,deque
    for ti,tr in enumerate(m.tracks):
        clock=0;active=defaultdict(deque);channels=defaultdict(list);prog={};label=tr.name or ''
        for msg in tr:
            clock+=msg.time;b=clock/ppq
            if msg.type=='set_tempo' and msg.tempo>0:tempi[b]=round(6e7/msg.tempo,6)
            elif msg.type=='time_signature' and meter is None:meter=[msg.numerator,msg.denominator]
            elif msg.type=='marker':markers.append([b,msg.text[:60]])
            elif msg.type=='program_change':prog[msg.channel]=msg.program
            elif msg.type=='note_on' and msg.velocity:
                active[(msg.channel,msg.note)].append((b,msg.velocity))
            elif msg.type in ('note_off','note_on'):
                key=msg.channel,msg.note
                if active[key]:
                    st,v=active[key].popleft()
                    channels[msg.channel].append([round(st,7),round(max(1/ppq,b-st),7),msg.note,v,msg.channel])
        for (ch,key),q in active.items():
            for b,v in q:channels[ch].append([b,max(.25,clock/ppq-b),key,v,ch])
        for ch,notes in channels.items():
            name=(label or ('MIDI '+str(len(tracks)+1)))+(f' ch {ch+1}' if len(channels)>1 else '')
            gm=prog.get(ch,0)
            t=track(name,len(tracks),guess(name,gm,ch))
            t.update(source=src,sourceIndex=ti,channel=ch,program=gm,notes=sorted(notes),drum=ch==9,cc=extract_cc(tr,ch,ppq))
            tracks.append(t)
    return {'tracks':tracks,'tempo':[[k,v] for k,v in sorted(tempi.items())],'meter':meter or [4,4],'markers':sorted(markers),'conductor':src,'ppq':ppq}
def export_midi(p):
    ppq=p.get('ppq',960);ppq=ppq if isinstance(ppq,int) and 24<=ppq<32768 else 960
    out=mido.MidiFile(type=1,ticks_per_beat=ppq,charset='utf-8')
    cache={}
    def source(key):
        if key not in cache:cache[key]=midi_read(p['id'],key)
        return cache[key]
    def write(label,events):
        tr=out.add_track(label);end=0
        for tick,order,m in sorted(events,key=lambda x:(x[0],x[1])):
            tr.append(m.copy(time=max(0,tick-end)));end=tick
    a,b=p['meter']
    ev=[(0,0,mido.MetaMessage('time_signature',numerator=a,denominator=b))]
    for beat,v in p['tempo']:ev.append((round(beat*ppq),1,mido.MetaMessage('set_tempo',tempo=round(6e7/v))))
    for beat,name in p.get('markers',[]):ev.append((round(beat*ppq),2,mido.MetaMessage('marker',text=name)))
    if p.get('conductor'):
        src=source(p['conductor'])
        seen=set()
        for tr in src.tracks:
            pos=0
            for m in tr:
                pos+=m.time
                if m.type=='key_signature' or (m.type=='time_signature' and pos>0):
                    tag=(pos,m.type)
                    if tag not in seen:ev.append((round(pos*ppq/src.ticks_per_beat),0,m));seen.add(tag)
    write(p['title'],ev)
    programs={'pno':0,'vln':48,'vc':42,'horn':60,'flute':73,'choir':52,'harp':46,'hps':6,'organ':19,'guitar':25,'bass':43,'bells':14,'kit':0,'pad':89,'lead':80,'vshort':45,'pizz':45,'timp':47}
    from desktop.timbres import PROGRAMS
    programs.update(PROGRAMS)
    programs.update(bank_glock=9,bank_sax=66,bank_strum=25,bank_organ=19,bank_harpsichord=6,
                    bank_zither=107,bank_ocarina=79,bank_bell=14,wire_clean=27,wire_amp=30,wire_palm=28,
                    wa_bridge=106,wa_silk=107,wa_breath=77,edm_stack=81,edm_low=38)
    for index,t in enumerate(p['tracks']):
        if not t['notes']:continue
        ch=int(t.get('channel',9 if t.get('drum') else index%15+(index%15>=9)))
        events=[]
        if t.get('source'):
            src=source(t['source']);clock=0
            for msg in src.tracks[t['sourceIndex']]:
                clock+=msg.time
                if msg.type=='control_change' and str(msg.control) in t.get('cc',{}):continue
                if msg.type in ['control_change','pitchwheel','aftertouch','polytouch','program_change','midi_port','lyrics','instrument_name'] and getattr(msg,'channel',ch)==ch and not (t.get('overrideVoice') and msg.type=='program_change'):
                    events.append((round(clock*ppq/src.ticks_per_beat),0,msg))
        if not any(x[2].type=='program_change' for x in events):
            events.append((0,0,mido.Message('program_change',program=programs.get(t['voice'],0),channel=ch)))
        for k,points in t.get('cc',{}).items():
            for pos,value in points:
                events.append((round(pos*ppq),0,mido.Message('control_change',channel=ch,control=int(k),value=int(value))))
        for pos,dur,n,vel,c in t['notes']:
            # New tracks may still carry a placeholder channel on their notes.
            if not t.get('source'):c=ch
            at=round(pos*ppq);end=max(at+1,round((pos+dur)*ppq))
            events.append((at,2,mido.Message('note_on',note=int(n),velocity=int(vel),channel=int(c))))
            events.append((end,1,mido.Message('note_off',note=int(n),velocity=0,channel=int(c))))
        write(t['name'],events)
    buf=io.BytesIO();out.save(file=buf);return buf.getvalue()
def ingest(i,filename,raw,record=False):
    init(i)
    ext=Path(filename).suffix.lower();name=slug(Path(filename).stem)
    h=hashlib.sha256(raw).hexdigest()[:16]
    ismid=ext in ['.mid','.midi']
    if not ismid:
        must(ext in ['.wav','.aif','.aiff','.flac','.ogg','.mp3'],'WAV・FLAC・MP3・AIFF・OGG・標準MIDIファイルを読み込めます')
        info=sf.info(io.BytesIO(raw));must(0<info.duration<14400 and info.channels in (1,2),'4時間未満のモノラルかステレオの音声を選んでください')
    else:must(raw[:4]==b'MThd' and len(raw)<16000000,'無効なMIDIです')
    sub='midi' if ismid else 'recordings' if record else 'audio'
    with LOCK:
        existing=next(inside(i,sub).glob('*--'+h+'.*'),None)
        f=existing or inside(i,sub,name+'--'+h+ext)
        if not existing:atomic(f,raw)
        src=sub+'/'+f.name
    if ismid:return midi_import(i,src)
    return {'tracks':[track(name,0,'pno',src,info.duration)]}
