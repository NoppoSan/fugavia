"""The local equipment catalog. Discovery never loads plugin code."""
from library import *
import subprocess,struct,ctypes,queue,atexit,weakref
ROOT=APP/'devices'
HOST=APP/'native/fugavia-host.exe'
FORMATS={'.clap','.vst3','.sf2','.sfz','.wav','.flac','.aif','.aiff'}
EXTERNAL={'clap','vst3','sf2'}
def param(k,label,a,b,x,step=1,unit=''):
    return dict(id=k,name=label,min=a,max=b,initial=x,step=step,unit=unit)
def wet(x=22):return param('mix','ウェット',0,100,x,1,'%')
def eqp(k,f):return param(k,f,-15,15,0,.1,'dB')
def fx(op,name,*params):return dict(kind='fx',op=op,name=name,format='native',vendor='Fugavia',params=params)
CENTRES=tuple(round(1000*2**(i/3),2) for i in range(-17,14))
from desktop import bronze
INSTRUMENTS={bronze.KEY:bronze.description(param)}
BUILTIN={
 'modal_eq':fx(9,'共鳴の調整',param('root','基準周波数',32,1500,98,.01,'Hz'),
    param('weight','胴の響き',-9,9,0,.1,'dB'),param('focus','音程の輪郭',-9,9,0,.1,'dB'),
    param('beating','濁る倍音の抑制',0,18,3,.1,'dB'),param('strike','打ち出し',-6,8,0,.1,'dB'),
    param('bloom','打撃後の余韻',-12,6,0,.1,'dB')),
 'graphic':fx(8,'31バンド グラフィックEQ',*(param('band'+str(i),str(hz)+' Hz',-18,12,0,.1,'dB')
                                        for i,hz in enumerate(CENTRES))),
 'hall':fx(1,'ホールリバーブ',param('decay','残響時間',.15,8,2.4,.05,'s'),param('damp','高域の減衰',0,100,42,1,'%'),wet(),param('pre','初期遅延',0,160,23,1,'ms')),
 'delay':fx(2,'ステレオディレイ',param('time','間隔',1,1500,335,1,'ms'),param('feedback','反復',0,90,34,1,'%'),wet(18)),
 'comp':fx(3,'コンプレッサー',param('threshold','しきい値',-60,0,-18,.5,'dB'),param('ratio','比率',1,20,3,.1,'×'),param('attack','アタック',.1,200,12,.1,'ms'),param('release','リリース',10,1000,120,1,'ms'),param('makeup','補正',-12,18,2,.1,'dB')),
 'eq':fx(0,'3バンドEQ',eqp('low','低域 130 Hz'),eqp('mid','中域 1 kHz'),eqp('high','高域 6.7 kHz')),
 'lowcut':fx(5,'ローカット',param('freq','カットオフ',20,5000,90,1,'Hz')),
 'drive':fx(4,'サチュレーション',param('drive','ドライブ',0,36,6,.5,'dB'),wet(35)),
 'width':fx(6,'ステレオ幅',param('width','幅',0,200,120,1,'%'))
}
def catalog():
    path=ROOT/'catalog.json'
    if not path.exists():return {}
    must(path.resolve()==path,'機材フォルダを確認してください')
    return load(path)
def update(key,entry):
    with LOCK:
        items=catalog()
        if entry:items[key]=entry
        else:items.pop(key,None)
        dest=ROOT/'catalog.json';tmp=ROOT/('.'+uid()+'.tmp')
        must(ROOT.resolve()==ROOT and dest.resolve()==dest)
        with tmp.open('xb') as f:f.write(dump(items))
        tmp.replace(dest)
def devices():
    from desktop.banks import catalog as factory
    from desktop import live_voice, mix_bus
    return {**factory(),**catalog(),**live_voice.catalog(param),**BUILTIN,**INSTRUMENTS,**mix_bus.catalog(param)}
def public():
    result = {}
    for k,d in devices().items():
        item = {a:b for a,b in d.items() if a not in ('regions','binary')}
        if d.get('regions'):
            rows=d['regions']
            item.update(samples=len({r['path'] for r in rows}), layers=len(set(r['lv'] for r in rows)),
                        rounds=max(r.get('seq',1) for r in rows))
        result[k]=item
    return result
def digest(p):
    with p.open('rb') as f:return hashlib.file_digest(f,'sha256').hexdigest()
def local(raw):
    raw=str(raw).strip().strip('"')
    must(re.match(r'^[A-Za-z]:[\\/]',raw) and ':' not in raw[2:] and not re.search(r'[\x00-\x1f*?<>|"]',raw),'ローカルの絶対パスを指定してください')
    p=Path(raw)
    must('..' not in p.parts and p.resolve()==p and p.suffix.lower() in FORMATS,'非対応のファイルかリンクです')
    must(ctypes.windll.kernel32.GetDriveTypeW(p.anchor) in (2,3,6),'ローカルドライブを指定してください')
    return p
def binary(p):
    if p.is_dir() and p.suffix.lower()=='.vst3':
        child=p/'Contents'/'x86_64-win' /p.name
        if not child.exists():child=next(child.parent.glob('*.vst3'),child)
        p=local(child)
    must(p.is_file() and 0<p.stat().st_size<1100000000,'ファイルが見つからないか、サイズ超過です')
    return p
def info(raw,role='sample'):
    p=local(raw);f=binary(p);fmt=p.suffix[1:].lower()
    if fmt in ('clap','vst3'):
        with f.open('rb') as h:
            must(h.read(2)==b'MZ','Windowsプラグインではありません')
            h.seek(60);h.seek(int.from_bytes(h.read(4),'little'))
            must(h.read(6)==b'PE\0\0\x64\x86','Windows x64 専用です')
    if fmt not in EXTERNAL|{'sfz'}:fmt='ir' if role=='ir' else 'sample'
    return dict(path=str(p),binary=str(f),name=p.stem,format=fmt,size=f.stat().st_size,sha=digest(f))
def roots():
    for k in ('VST3','CLAP','Instruments','IR'):yield ROOT/k
    for k in ('VST3','CLAP'):
        for env,tail in [('CommonProgramFiles',''),('LOCALAPPDATA','Programs/Common'),('LOCALAPPDATA','Programs/Common Files')]:
            if os.getenv(env):yield Path(os.environ[env])/tail/k
def scan():
    out={};folders=list(roots())
    for d in folders:
        if d.resolve()!=d or not d.is_dir():continue
        for dirname,dirs,files in os.walk(d):
            p=Path(dirname)
            if p.resolve()!=p:dirs[:]=[];continue
            bundles=[k for k in dirs if k.lower().endswith('.vst3')]
            dirs[:]=[k for k in dirs if k not in bundles and (p/k).resolve()==p/k and len(p.parts)<len(d.parts)+8]
            for k in sorted(files+bundles):
                file=p/k
                if file.suffix.lower() in FORMATS:
                    out[str(file)]=dict(name=file.stem,path=str(file),role='ir' if d==ROOT/'IR' else 'sample')
                    if len(out)>=1000:break
            if len(out)>=1000:break
        if len(out)>=1000:break
    return {'found':list(out.values()),'folders':list(map(str,folders))}
def check_audio(f,ir=False):
    a=sf.info(f)
    must(a.channels in (1,2) and 0<a.frames<=a.samplerate*(12 if ir else 120) and a.frames<=16000000,'音源はモノ／ステレオで120秒以内、IRは12秒以内です')
def keyval(v):
    if str(v).isdigit():return int(v)
    m=re.fullmatch('([a-gA-G])([#b]?)(-?[0-9])',v)
    must(m,'SFZ のキー指定を確認してください')
    return (int(m[3])+1)*12+[0,2,4,5,7,9,11]['cdefgab'.index(m[1].lower())]+{'#':1,'b':-1,'':0}[m[2]]
def regions(p):
    must(p.stat().st_size<5000000)
    txt=re.sub(r'//[^\n]*','',p.read_text('utf-8-sig'))
    must(not re.search(r'(?m)^\s*#',txt),'SFZ の外部読み込み・マクロには対応していません')
    out=[];g={};grp={};base='';cache={}
    for section,body in re.findall(r'<(\w+)>([^<]*)',txt):
        vals={k:v.strip() for k,v in re.findall(r'(\w+)\s*=\s*(.*?)(?=\s+\w+\s*=|$)',body.strip(),re.S)}
        if section=='control':base=vals.get('default_path','')
        if section=='global':g=vals;grp={}
        if section=='group':grp=vals
        if section!='region':continue
        v={**g,**grp,**vals}
        rel=Path(base)/v.get('sample','')
        must(not rel.anchor and '..' not in rel.parts and rel.suffix.lower() in FORMATS-{'.clap','.vst3','.sf2','.sfz'},'SFZ 音源は同じフォルダ内の相対パスを指定してください')
        f=local(p.parent/rel)
        if f not in cache:check_audio(f);cache[f]=digest(f)
        k=v.get('key')
        lo=keyval(v.get('lokey',k or '0'));hi=keyval(v.get('hikey',k or '127'));root=keyval(v.get('pitch_keycenter',k or '60'))
        must(0<=lo<=hi<=127 and 0<=root<=127)
        loop=v.get('loop_mode') in ('loop_continuous','loop_sustain')
        out.append(dict(path=str(f),sha=cache[f],lo=lo,hi=hi,root=root,lv=int(v.get('lovel',1)),hv=int(v.get('hivel',127)),
                        start=max(0,int(v.get('loop_start',0))),end=int(v.get('loop_end',-1))+1 if loop else -1))
        row=out[-1]
        if 'sw_last' in v:
            row['switch']=keyval(v['sw_last'])
            must(0<=row['switch']<=127,'奏法キーは MIDI 0 ～ 127 です。')
            row['label']=v.get('sw_label',str(row['switch']))[:32]
            if 'sw_default' in v:row['default']=keyval(v['sw_default'])
        seq=int(v.get('seq_length',1))
        pos=int(v.get('seq_position',1))
        must(1<=seq<=128 and 1<=pos<=seq and 1<=row['lv']<=row['hv']<=127,'SFZ の強弱または連打の範囲が不正です')
        if seq>1:row.update(seq=seq,pos=pos)
        for op in ('ampeg_attack','ampeg_release','volume'):
            if op in v:
                val=float(v[op]);must(number(val,-72 if op=='volume' else 0,18 if op=='volume' else 8))
                row[op]=val
        must(len(out)<=4096)
    must(out,'SFZ の region がありません')
    return out
def register(x):
    must(x.get('confirm') is True,'利用する機材を確認してください')
    d=info(x['path'],x.get('role'))
    must(d['sha']==x.get('sha'),'ファイルが変わりました。再確認してください')
    fmt=d['format'];p=Path(d['binary'])
    d.update(kind='instrument',params=[],vendor='',license=str(x.get('license',''))[:180],latency=0)
    if fmt in EXTERNAL:
        runner=Worker(d)
        try:
            report=runner.report
            must(report['kind'] in ('fx','instrument') and len(report['params'])<=1024)
            for k in ('name','kind','vendor','params','latency','presets'):d[k]=report[k]
            if fmt=='sf2':d['name']=p.stem
        finally:runner.close()
    elif fmt=='sfz':
        d['regions']=regions(p)
        arts={str(r['switch']):r['label'] for r in d['regions'] if 'switch' in r}
        if arts:
            d['switches']=arts
            d['defaultSwitch']=next((r['default'] for r in d['regions'] if 'default' in r),int(next(iter(arts))))
            must(str(d['defaultSwitch']) in arts,'sw_default の奏法が見つかりません。')
        d['drum']=x.get('drum') is True
        d['generated']=x.get('generated') is True
    else:
        check_audio(p,fmt=='ir')
        if fmt=='ir':d.update(kind='fx',params=[wet(25)])
        else:d['params']=[param('root','基準音 MIDI',0,127,60)]
    key='dev_'+fmt+'_'+d['sha'][:20]
    update(key,d)
    return key
def check_params(meta,params):
    must(isinstance(params,dict) and len(params)<=1024)
    keys={a['id']:a for a in meta['params']}
    for k,v in params.items():
        must(k in keys and number(v,keys[k]['min'],keys[k]['max']),'パラメータの範囲を確認してください')
def validate_racks(p):
    all_devices=devices()
    from desktop import live_voice, mix_bus
    for row in [p,*p['tracks']]:
        live_voice.validate(row)
        mix_bus.validate(row,row is p)
        fx=row.get('fx',[])
        must(isinstance(fx,list) and len(fx)<=24,'FXは各24台までです')
        for slot in fx:
            key=clean_id(slot['device']);d=all_devices.get(key)
            must(type(slot.get('bypass',False)) is bool)
            if d:
                must(d['kind']=='fx')
                check_params(d,slot.get('params',{}))
            else:must(key.startswith('dev_'),'機材が見つかりません')
            if slot.get('range') is not None:
                a,b=slot['range'];must(number(a,0,1e6) and number(b,a,1e6) and b>a)
        if row is not p:
            if row.get('mode')=='audio' and row.get('voice')=='':continue
            if 'mallet' in row:
                path=row['mallet']
                must(isinstance(path,str) and re.fullmatch(r'audio/[a-zA-Z0-9_-]+\.flac',path))
                must(number(row.get('strikeHz'),30,4000))
                must(all(ref['src']!=path for ref in p.get('references',[])))
            key=clean_id(row['voice']);d=all_devices.get(key)
            if d:
                must(d['kind']=='instrument')
                check_params(d,row.get('voiceParams',{}))
def values(meta,params):
    check_params(meta,params)
    return {p['id']:params.get(p['id'],p['initial']) for p in meta['params']}

_active=weakref.WeakSet()
def close_all():
    for w in list(_active):w.close()
atexit.register(close_all)
def exchange(proc,tasks,replies):
    try:
        line=proc.stdout.readline(2000001)
        if not line.endswith(b'\n'):raise ValueError()
        replies.put(json.loads(line.decode('utf8','replace')))
        while True:
            task=tasks.get()
            if task is None:break
            data,n=task
            proc.stdin.write(data);proc.stdin.flush()
            out=proc.stdout.read(n*8)
            if len(out)!=n*8:raise ValueError()
            replies.put(out)
    except Exception:replies.put(None)
    finally:
        try:proc.stdin.close();proc.wait(timeout=.7)
        except Exception:proc.kill()
        proc.stdout.close()
class Worker:
    proc=None
    def __init__(self,d):
        fmt=d['format'];f=local(d['binary'])
        must(fmt in EXTERNAL and f.suffix.lower()=='.'+fmt and digest(f)==d['sha'],'登録時と機材が異なります。再確認してください')
        self.name=d['name'];self.inbox=queue.Queue();self.outbox=queue.Queue()
        self.proc=subprocess.Popen([str(HOST),fmt,str(f)],cwd=HOST.parent,stdin=subprocess.PIPE,stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,creationflags=subprocess.CREATE_NO_WINDOW)
        self.thread=threading.Thread(target=exchange,args=(self.proc,self.inbox,self.outbox),daemon=True)
        self.thread.start();_active.add(self)
        self.report=self.wait(22)
        self.initial=True
    def wait(self,limit):
        try:result=self.outbox.get(timeout=limit)
        except queue.Empty:result=None
        if result is None:
            self.close(True)
            raise ValueError(self.name+' を処理できません。形式、依存ライブラリと認証を確認するか、機材を外してください')
        return result
    def process(self,x,start,tempo,params,events=()):
        must(self.proc is not None and self.proc.poll() is None,'機材が終了しました。再生を再開してください')
        n=len(x)
        controls=b'' if not self.initial else b''.join(struct.pack('<If',int(k),v) for k,v in params.items())
        self.initial=False
        header=struct.pack('<IIIqd',n,len(events),len(controls)//8,start,tempo)
        notes=b''.join(struct.pack('<4I',*e) for e in events)
        self.inbox.put((header+notes+controls+x.tobytes(),n))
        return np.frombuffer(self.wait(12),'<f4').reshape(n,2).copy()
    def close(self,kill=False):
        proc,self.proc=self.proc,None
        if proc:
            if kill and proc.poll() is None:proc.kill()
            self.inbox.put(None)
            self.thread.join(1)
            if proc.poll() is None:proc.kill()
            _active.discard(self)
    def __del__(self):self.close()
