"""Opt-in CC0 recordings. No plugins or remote code. Pitches in the source use C3=60."""
from collections import defaultdict
import functools, json, hashlib, re
from pathlib import Path
ROOT=Path(__file__).resolve().parents[1]
REV='c1ea7bcc3c7309650ab0da9d15c9cd1fbc4a4c7e'
NAMES={'organ':'大聖堂のオルガン','harpsichord':'フランス式チェンバロ','bell':'チューブラーベル',
       'drum':'コンサート・ドラム','zither':'ダン・チャイン（ベトナム箏）','sax':'テナーサックス',
       'strum':'ストラムスティック','glock':'グロッケン','ocarina':'オカリナ'}
def manifest(root):
    data=root/'spec/studio-samples.json'
    if not data.is_file():return []
    rows=json.loads(data.read_text('utf-8-sig'))
    if len(rows)>600:raise ValueError('Too many samples')
    for key,n,v,source,h,size in rows:
        if (key not in NAMES or not 0<=n<=127 or not 1<=v<=8 or not source.endswith('.wav')
            or '..' in source or not re.fullmatch('[a-f0-9]{64}',h) or not 44<size<14000000):
            raise ValueError('Invalid recording manifest')
    return rows

@functools.lru_cache(maxsize=3)
def _build(root,stamp):
    folder=root/'instruments/studio'
    if not stamp or folder.resolve()!=folder:return {}
    patches=defaultdict(lambda:defaultdict(lambda:defaultdict(list)))
    incomplete=set()
    for key,n,v,source,h,size in manifest(root):
        f=folder/(h+'.wav')
        if not f.is_file() or f.stat().st_size!=size:
            incomplete.add(key)
        patches[key][n][v].append((str(f),h))
    result={}
    for key,keys in patches.items():
        if key in incomplete:continue
        regions=[]
        iskit=key=='drum'
        for note in range(128):
            root_note=min(keys,key=lambda k:abs(k-note))
            if iskit:
                root_note=36 if note<=36 else 38 if note in (37,38,39,40) else 42 if note==42 else 44 if note==44 else 46 if note==46 else 43 if note<=45 else 48 if note in (47,48,50) else 49 if note in (49,52,55,57) else 51
            if not iskit:
                if note and root_note==regions[-1]['root']:
                    for r in reversed(regions):
                        if r['root']!=root_note:break
                        r['hi']=note
                    continue
            layers=keys[root_note]
            for j,v in enumerate(sorted(layers)):
                for a,(path,h) in enumerate(layers[v]):
                    regions.append(dict(path=path,sha=h,root=note if iskit else root_note,
                        lo=note,hi=note,lv=1+127*j//len(layers),hv=127*(j+1)//len(layers),
                        seq=len(layers[v]),pos=a+1,start=0,end=-1,ampeg_release=.72 if iskit else .38))
        result['bank_'+key]=dict(name=NAMES[key]+'  収録',kind='instrument',format='sfz',
             regions=regions,params=[],drum=iskit,license='VCSL · CC0 1.0',factory=True)
    return result

def catalog(root=ROOT):
    d=root/'instruments/studio'
    return _build(root,d.stat().st_mtime_ns if d.is_dir() else 0)

def install():
    from urllib.request import urlopen
    from urllib.parse import quote
    import tempfile
    dest=ROOT/'instruments/studio'
    if dest.resolve()!=dest:raise ValueError('Invalid folder')
    dest.mkdir(parents=True,exist_ok=True)
    for key,n,v,source,h,size in manifest(ROOT):
        f=dest/(h+'.wav')
        if f.exists():
            if f.resolve()!=f or hashlib.sha256(f.read_bytes()).hexdigest()!=h:raise ValueError(f.name)
            continue
        with urlopen('https://raw.githubusercontent.com/sgossner/VCSL/'+REV+'/'+quote(source),timeout=45) as r:
            data=r.read(size+1)
        if (len(data)!=size or hashlib.sha256(data).hexdigest()!=h or
             data[:4]!=b'RIFF' or data[8:12]!=b'WAVE'):raise ValueError('Recording verification failed')
        with tempfile.TemporaryDirectory(dir=dest) as tmp:
            path=Path(tmp)/'verified.wav'
            path.write_bytes(data)
            path.rename(f)
        print(key,n,v,flush=True)
if __name__=='__main__':install()
