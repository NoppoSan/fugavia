"""Read-only view of the document supplied by the desktop, never by the peer."""
import threading
import time
from collections import defaultdict

import numpy as np

import library as lib
import engine
import equipment
from desktop import rebuild_compare as meter, techniques

PAGE = 128


class Refused(Exception):
    pass


def require(ok, message='引数または選択を確認してください。'):
    if not ok:
        raise Refused(message)


def bounded(text, length=100):
    return ''.join(c for c in str(text) if c.isprintable())[:length]


def catalog(kind):
    # Explicit whitelist. Device records may also contain paths, binary or preset state.
    rows = {}
    if kind == 'instrument':
        rows = {key: dict(id=key, name=name, params=[]) for key, name in engine.VOICES.items()}
    for key, item in equipment.devices().items():
        if item.get('kind') != kind:
            continue
        params = [{k: bounded(p[k]) if isinstance(p[k], str) else p[k] for k in ('id','name','min','max','step','unit','initial') if k in p}
                  for p in item.get('params', [])]
        rows[key] = dict(id=key, name=bounded(item['name']), params=params)
    return list(rows.values())


def chord(pitches):
    pcs = {int(k) % 12 for k in pitches}
    for root in sorted(pcs):
        for suffix, shape in (('', {0,4,7}), ('m', {0,3,7}), ('dim', {0,3,6}),
                              ('7', {0,4,7,10}), ('maj7', {0,4,7,11}), ('m7', {0,3,7,10})):
            if {(k-root) % 12 for k in pcs} == shape:
                return 'C C# D Eb E F F# G Ab A Bb B'.split()[root]+suffix
    return None


def analyze(tracks, meter_info, length):
    count = sum(len(t['notes']) for t in tracks)
    require(count <= 4096, '解析する範囲を4096音以内に絞ってください。')
    pitches, together = [], defaultdict(set)
    for t in tracks:
        if t.get('drum') or t.get('channel') == 9:
            continue
        for a, _, k, _, channel in t['notes']:
            if channel == 9:
                continue
            pitches.append(k)
            together[round(a, 4)].add(k)
    hits = techniques.analyze(tracks, meter_info) if count else []
    return dict(notes=count, pitch=[min(pitches), max(pitches)] if pitches else None,
                notesPerBeat=count/length if length else 0, techniques=hits[:100],
                techniquesTotal=len(hits), chords=[dict(beat=t, name=chord(ns))
                for t, ns in sorted(together.items()) if chord(ns)][:128])


def render(doc, tracks, start, end, master, deadline):
    """Render only the projected tracks and events. Never launch a plugin host."""
    tm = lib.Tempo(doc)
    at = round(tm.sec(start)*lib.F)
    size = round(tm.sec(end)*lib.F)-at
    require(0 < size <= 60*lib.F, '音の測定は60秒以内の選択で実行してください。')
    devices = equipment.devices()
    safe = {k:v for k,v in devices.items() if v.get('format') in ('native','sample','sfz','ir','player','mixer')}
    for row in tracks + ([doc] if master else []):
        keys = [f['device'] for f in row.get('fx', []) if not f.get('bypass')]
        if row.get('mode') != 'audio' and 'voice' in row and row['voice'] in devices:
            keys.append(row['voice'])
        require(all(k in safe or (k not in devices and k in engine.VOICES) for k in keys),
                '外部プラグインの起動が必要な測定はできません。')
    source = dict(doc, tracks=tracks, references=[], fx=doc.get('fx', []) if master else [],
                  master=doc.get('master', 0) if master else 0)
    out = np.zeros((size, 2), 'f')
    with engine.Mixer(source, devices=safe) as mix:
        for offset in range(0, size, 8192):
            require(time.monotonic() < deadline, '処理時間を超えました。範囲を短くしてください。')
            block = out[offset:offset+8192]
            if master:
                block[:] = mix.render(at+offset, len(block))[0]
            else:
                for strip in mix.strips:
                    block += strip.render(at+offset, len(block))
    return out


def profile(audio):
    envelope, total = meter._envelope(audio, lib.F, len(audio))
    if not total:
        return dict(silent=True, rmsDb=None, bands=[])
    energy = meter._spectrum(audio, lib.F)
    bands = [dict(hz=r['hz'], powerDb=r['referenceDb'], panDb=r['referencePanDb'])
             for r in meter._bands(energy, energy)]
    return dict(silent=False, rmsDb=float(10*np.log10(total/(2*len(audio)))),
                rmsPercentilesDb=[float(20*np.log10(max(v, 1e-6)))
                                  for v in np.percentile(envelope, [10,50,90])], bands=bands)


class Selection:
    """One immutable UI group. Only the UI supplies indices, clip IDs or filters."""
    def __init__(self, spec, doc, sid, version):
        self.spec = spec
        self.ids = set(spec['tracks'])
        self.indices = set(spec.get('indices', []))
        self.kind = spec['kind']
        self.a, self.b = spec['start'], spec['end']
        self.low, self.high = spec.get('pitch', (0,127))
        require(self.kind in ('range','whole','bars','marker','notes','pitch','wave','gear','master'))
        require(0 <= self.a <= self.b <= 1e6 and 0 <= self.low <= self.high <= 127)
        require(self.kind not in ('notes','wave') or len(self.ids)==1)
        require(self.kind != 'notes' or self.indices)
        self.stale = spec.get("stale") is True
        self.rows = [] if self.stale else self.project(doc)
        self.count = sum(len(t['notes']) for t in self.rows)
        self.info = dict(selection_id=sid, version=version, stale=self.stale, name=bounded(spec['name']),
                         color=spec['color'], locked=spec.get('locked') is True, kind=self.kind,
                         tracks=sorted(self.ids), start=self.a, end=self.b, notes=self.count)
        for k in ('pitch','marker','clip','gear','first','last'):
            if k in spec:
                val = spec[k]
                if k == 'gear':
                    val = {key:bounded(v) if isinstance(v,str) else v for key,v in val.items()
                           if key in ('device','param','label','value','slot','master')}
                self.info[k] = bounded(val) if isinstance(val,str) else val

    def project(self, doc):
        rows = []
        for track in doc['tracks']:
            if track['id'] not in self.ids or self.kind in ('master','gear'):
                continue
            notes, indices, clips = [], [], []
            if self.kind != 'wave':
                for ix, n in enumerate(track['notes']):
                    if self.kind == 'notes' and ix not in self.indices:
                        continue
                    # No notes crossing either edge and no neighbouring voices.
                    if self.a <= n[0] < self.b and n[0]+n[1] <= self.b and self.low <= n[2] <= self.high:
                        notes.append(n)
                        indices.append(ix)
            if self.kind not in ('notes','pitch'):
                clips = [c for c in track['clips'] if self.kind != 'wave' or c['id']==self.spec['clip']]
            # A selected score must be measured as MIDI, even on a linked track.
            mode = 'audio' if self.kind=='wave' else 'midi' if self.kind in ('notes','pitch') else track['mode']
            rows.append(dict(track, notes=notes, _indices=indices, clips=clips, mode=mode, mute=False, solo=False))
        return rows

    def page(self, number):
        require(type(number) is int and 0 <= number <= 100000)
        skip = number*PAGE
        data = []
        for t in self.rows:
            if skip >= len(t['notes']):
                skip -= len(t['notes'])
                continue
            cues={(b,n):dict(articulation=s,delay=ms,intensity=g) for b,n,s,ms,g,_ in t.get('phrasing',[])}
            data.extend(dict(track=t['id'], index=t['_indices'][ix], beat=a, duration=d, pitch=k, velocity=v, channel=c, **cues.get((a,k),{}))
                        for ix,(a,d,k,v,c) in enumerate(t['notes'][skip:skip+PAGE-len(data)], skip))
            skip = 0
            if len(data)==PAGE:
                break
        return dict(notes=data, page=number, total=self.count,
                    nextPage=number+1 if (number+1)*PAGE < self.count else None)

    def audio(self, doc, deadline, reference=False):
        require(self.kind!='gear', '機材の選択に音声は含まれません。')
        if self.kind=='master':
            tracks = doc['tracks']
        elif reference:
            # An index into an old line cannot safely identify a rewritten note.
            require(self.kind!='notes', '原案の比較には時間範囲を選択してください。')
            tracks = self.project(doc)
        else:
            tracks = self.rows
        return render(doc, tracks, self.a, self.b, self.kind=='master', deadline)


def compare_parts(doc, args, deadline):
    """Beat-aligned reference vs audible MIDI desks, before master processing."""
    import soundfile as sf
    a,b = args.get('start'),args.get('end')
    require(lib.number(a,0,1e6) and lib.number(b,a,1e6) and b>a)
    indices = [args['stem']] if 'stem' in args else [0,1,2,4,5]
    tm=lib.Tempo(doc)
    start, end = [round(tm.sec(t)*lib.F) for t in (a,b)]
    require(0<end-start<=60*lib.F,'比較する範囲は60秒までです。')
    rows=[]
    for k in indices:
        require(type(k) is int and k in (0,1,2,4,5),'声は音声クリップです。楽器を指定してください。')
        stem=next((r for r in doc.get('references',[]) if r.get('stemIndex')==k),None)
        missing=dict(stem=k,status='missing')
        if stem is None:
            rows.append(missing)
            continue
        path=lib.media(doc['id'],stem['src'])
        if not path.is_file():
            rows.append(missing)
            continue
        with sf.SoundFile(path) as wave:
            require(wave.samplerate==lib.F and wave.channels in (1,2))
            ref=np.zeros((end-start,wave.channels),'f')
            if start<len(wave):
                wave.seek(start)
                count=min(len(wave),end)-start
                ref[:count]=wave.read(count,dtype='float32',always_2d=True)*stem.get('scale',1.)
        tracks=[t for t in doc['tracks'] if t.get('sourceRole')=='notes' and t.get('stemIndex')==k]
        require(all(t['mode']=='midi' and not t['clips'] for t in tracks))
        out=render(doc,[t for t in tracks if not t['mute']],a,b,False,deadline)
        result=meter.compare(ref,out)
        status='reference_silent' if result['referenceSilent'] else 'replay_silent' if result['replaySilent'] else 'measured'
        rows.append(dict(stem=k,status=status,tracks=[t['id'] for t in tracks],**result))
    return dict(parts=rows,start=a,end=b)


class View:
    def __init__(self, state):
        self.doc = state['doc']
        self.file = bounded(state.get('filename','無題').replace(chr(92),'/').split('/')[-1],180)
        self.original = state.get('original')
        self.version = state['version']
        prefix = state['epoch']
        self.original_id = prefix+'-original' if self.original else None
        self.length = state['length']
        specs = state['groups']
        self.groups = {}
        for i, g in enumerate(specs):
            sid = prefix+'-'+str(i)
            self.groups[sid] = Selection(g, self.doc, sid, self.version)

    def project(self):
        def params(values):
            return {bounded(k):v for k,v in values.items() if type(v) in (float,int)}
        def effects(row):
            return [dict(index=i,device=bounded(f['device']),bypass=bool(f.get('bypass')),
                         params=params(f.get('params',{})))
                    for i,f in enumerate(row.get('fx', []))]
        def curve(row):return [dict(beat=b,gain=v) for b,v in row.get('faderCurve',[])]
        tracks = [dict(id=t['id'], name=bounded(t['name']), instrument=bounded(t['voice']),
                       mode=t['mode'],solo=t['solo'],curve=curve(t),clipCount=len(t['clips']),strikeSource=bool(t.get('mallet')),
                       voiceParams=params(t.get('voiceParams',{})),volume=t['vol'], pan=t['pan'], mute=t['mute'], effects=effects(t),
                       stem=t.get("stemIndex"),notes=len(t['notes'])) for t in self.doc['tracks']]
        return dict(file=self.file,tracks=tracks,master=self.doc.get('master',0),curve=curve(self.doc),references=[bounded(r.get('name','')) for r in self.doc.get('references',[])], meter=self.doc['meter'], tempo=self.doc['tempo'],
                    lengthBeats=self.length, effects=effects(self.doc),
                    key=bounded(self.doc['key']) if self.doc.get('key') else None,
                    markers=[[a,bounded(title)] for a,title in self.doc.get('markers', [])])

    def target(self, args, tool):
        direct = {'track','start','end'} & args.keys()
        keys = {'selection_id','target'} & args.keys()
        if keys:
            require(not direct and len(keys)==1)
            sid = args[next(iter(keys))]
            require(isinstance(sid,str) and sid in self.groups, '選択が変わりました。get_selection を実行してください。')
            require(not self.groups[sid].stale, '固定した選択を指定し直してください。')
            return self.groups[sid]
        ids = [t['id'] for t in self.doc['tracks']]
        if 'track' in args:
            if tool=='compare' and self.original:
                ids += [t['id'] for t in self.original['tracks']]
            require(args['track'] in ids, '指定のトラックがありません。')
            ids = [args['track']]
        length=self.length
        if tool=='compare' and self.original:
            tm=lib.Tempo(self.original)
            for t in self.original['tracks']:
                length=max(length,max((n[0]+n[1] for n in t['notes']),default=0))
                for c in t['clips']:
                    length=max(length,tm.beat(tm.sec(c['at'])+c['len']))
        start, end = args.get('start',0), args.get('end',length)
        require(lib.number(start,0,1e6) and lib.number(end,start,1e6))
        require(end>start or (end==0 and not direct))
        master = tool in ('measure','compare') and 'track' not in args
        spec = dict(kind='master' if master else 'range', tracks=ids, start=start, end=end,
                    name='指定範囲',color='#7DC8BB')
        return Selection(spec,self.doc,None,self.version)

    def read(self, name, args, deadline):
        if name=='get_selection':
            return dict(groups=[g.info for g in self.groups.values()], original_id=self.original_id)
        if name=='get_project':
            return self.project()
        if name in ('list_instruments','list_effects'):
            return dict(devices=catalog('instrument' if name=='list_instruments' else 'fx'))
        if name=='inspect_attacks':
            from desktop.part_work import attacks
            return attacks(self.doc,args,deadline)
        if name=='compare_parts':
            return compare_parts(self.doc,args,deadline)
        group = self.target(args,name)
        if name=='get_notes':
            return group.page(args.get('page', 0))
        if name=='get_analysis':
            return analyze(group.rows, self.doc['meter'], group.b-group.a)
        if name=='measure':
            return profile(group.audio(self.doc, deadline))
        if name=='compare':
            require(self.original and args.get('original_id',self.original_id)==self.original_id, '比較する原案がありません。')
            a = group.audio(self.original, deadline, True)
            b = group.audio(self.doc, deadline)
            return meter.compare(a,b)
        raise Refused('読み取り専用の接続です。')


RANGE = ('selection_id','track','start','end')
PARAMS = dict(inspect_attacks=('track','start','end'),compare_parts=('start','end','stem'),get_selection=(), get_project=(), get_notes=RANGE+('page',),
              get_analysis=RANGE, list_instruments=(), list_effects=(),
              measure=RANGE+('target',), compare=RANGE+('original_id',))


class Session:
    """Cache only the most recent desktop projection. Peers cannot submit an epoch or state."""
    def __init__(self):
        self.lock = threading.Lock()
        self.version = -1
        self.epoch = self.view = None

    def current(self, x):
        with self.lock:
            if 'state' in x:
                state = x['state']
                if state['version'] > self.version:
                    self.view = View(state)
                    self.version, self.epoch = state['version'], state['epoch']
            require(self.view and self.epoch == x['epoch'], '選択が変わりました。選択を読み直してください。')
            return self.view


session = Session()


def query(x, cache=None):
    """The pipe supplies only name/arguments. State comes from the trusted WPF bridge."""
    try:
        deadline = time.monotonic()+8
        name, args = x['tool'], x['arguments']
        require(name in PARAMS and isinstance(args, dict) and set(args)<=set(PARAMS[name]))
        view = cache.current(x) if cache is not None else View(x['state'])
        result = view.read(name, args, deadline)
        result['version'] = view.version
        require(time.monotonic() < deadline and len(lib.dump(result)) <= 512000,
                '読み取る範囲を小さくしてください。')
        return dict(data=result)
    except Refused as exc:
        return dict(refused=str(exc))
    except Exception:
        # Plugin and media errors can carry local paths. Do not forward exceptions.
        return dict(refused='選択を読み取れません。Fugavia で選択を確認してください。')
