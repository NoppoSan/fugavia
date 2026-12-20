"""Import a user-authorized flat directory of audio. No scripts, model files or network."""
from pathlib import Path, PureWindowsPath
import functools
import hashlib
import io
import json
import os
import re
import stat
import tempfile
import threading

import numpy as np
import soundfile as sf

import equipment
from library import must, number, F

FORMAT = 'fugavia-pack/1'
KINDS = ('sustain', 'short', 'pluck', 'percussion', 'choir', 'guitar')
MEDIA_LIMIT = 32 * 1024 * 1024
TOTAL_LIMIT = 512 * 1024 * 1024
INDEX_LIMIT = 1024 * 1024
MAX_ROWS = 512
LOCK = threading.RLock()
PCM_ERROR = '対応する WAV または FLAC の単音を指定してください'


class PackError(ValueError):
    """Only these controlled messages may cross the MCP boundary."""


def _limit(actual, maximum, label):
    if actual > maximum:
        limit = f'{maximum:,} バイト'
        if maximum % (1024*1024) == 0:
            limit = f'{maximum//(1024*1024)} MiB（{limit}）'
        raise PackError(f'{label}は {actual:,} バイトです。上限は {limit} です。')


def _gain(peak):
    # One shared trim for the entire instrument. Leave room for crossfades.
    return min(64., .88 / peak)


def _plain(p, directory=False):
    s = p.lstat()
    must(not (getattr(s, 'st_file_attributes', 0) & stat.FILE_ATTRIBUTE_REPARSE_POINT)
         and (stat.S_ISDIR(s.st_mode) if directory else stat.S_ISREG(s.st_mode) and s.st_nlink == 1),
         'リンクや特殊ファイルは登録できません。')
    return s


def _folder(p):
    must(p.is_absolute() and not p.drive.startswith('\\\\') and '..' not in p.parts)
    for parent in reversed(p.parents):
        _plain(parent, True)
    _plain(p, True)
    must(p.resolve() == p)


def _read(p, limit):
    state = _plain(p)
    _limit(state.st_size, limit, '索引' if limit==INDEX_LIMIT else '単音')
    must(0 < state.st_size <= limit, 'ファイルの大きさを確認してください。')
    with p.open('rb') as stream:
        must(os.path.samestat(state, os.fstat(stream.fileno())))
        raw = stream.read(limit + 1)
    must(len(raw) == state.st_size)
    return raw


def _object(pairs):
    must(len(pairs) == len(dict(pairs)), '索引に同じ項目が重複しています。')
    return dict(pairs)


def _label(v, length):
    return type(v) is str and v == v.strip() and 0 < len(v) <= length and v.isprintable()


def _index(raw):
    spec = json.loads(raw.decode('utf-8-sig'), object_pairs_hook=_object)
    must(type(spec) is dict and set(spec) == {'format','id','name','kind','source','license','version','samples'})
    must(spec['format'] == FORMAT and spec['kind'] in KINDS)
    key = spec['id']
    must(type(key) is str and re.fullmatch('[a-z][a-z0-9_]{1,31}', key)
         and not PureWindowsPath(key).is_reserved(), 'パックのIDを確認してください。')
    for k, size in [('source', 500), ('license', 500), ('version', 128), ('name', 80)]:
        must(_label(spec[k], size), '出典・利用条件・版・名前を記入してください。')
    rows = spec['samples']
    must(type(rows) is list)
    if not 1 <= len(rows) <= MAX_ROWS:
        raise PackError(f'現在 {len(rows):,} 音です。1～{MAX_ROWS:,} 音を指定してください。')
    names = set()
    for r in rows:
        must(type(r) is dict and set(r) == {'file','pitch','root','velocity','articulation','sha256'})
        name = r['file']
        must(type(name) is str and re.fullmatch(r'[a-zA-Z0-9][a-zA-Z0-9_-]{0,79}\.(wav|flac)', name)
             and name.lower() not in names and not PureWindowsPath(name).is_reserved(), '素材名を確認してください。')
        names.add(name.lower())
        must(type(r['sha256']) is str and re.fullmatch('[0-9a-f]{64}', r['sha256']))
        must(type(r['pitch']) is int and 0 <= r['pitch'] <= 127 and number(r['root'], 0, 127))
        must(type(r['velocity']) is int and 1 <= r['velocity'] <= 127)
        must(type(r['articulation']) is str and re.fullmatch('[a-z][a-z_]{0,23}', r['articulation']))
    return spec


def _pcm(raw, row):
    must(hashlib.sha256(raw).hexdigest() == row['sha256'], '音源のSHA-256が一致しません。')
    try:
        return _decode(raw, row)
    except (RuntimeError, OSError) as exc:
        raise PackError(PCM_ERROR) from exc


def _decode(raw, row):
    with sf.SoundFile(io.BytesIO(raw)) as stream:
        if not (stream.format == Path(row['file']).suffix[1:].upper() and stream.channels in (1, 2)
                and stream.subtype in ('PCM_16','PCM_24','PCM_32','FLOAT')
                and 16000 <= stream.samplerate <= 96000 and .05 <= stream.frames / stream.samplerate <= 30):
            raise PackError(PCM_ERROR)
        y = stream.read(dtype='float32', always_2d=True)
        must(len(y) == stream.frames and np.isfinite(y).all() and 1e-6 < np.abs(y).max() <= 1.01,
             '無音、破損または過大な信号です。')
        return y, stream.samplerate


def storage():
    return equipment.ROOT / 'packs'


def install(folder, title, doc):
    from desktop import soundlab
    root = Path(folder)
    _folder(root)
    raw = _read(root/'pack.json', INDEX_LIMIT)
    spec = _index(raw)
    must(spec['name'] == title, '許可したパックの名前と一致しません。')
    files = {'pack.json'} | {r['file'] for r in spec['samples']}
    for entry in root.iterdir():
        must(entry.name in files, 'パック内には索引と対象の単音だけを置いてください。')
    blocked = soundlab.references(doc)
    size = 0
    for row in spec['samples']:
        length = _plain(root/row['file']).st_size
        _limit(length, MEDIA_LIMIT, '単音')
        size += length
    _limit(size, TOTAL_LIMIT, '単音の合計')
    with LOCK:
        area = storage()
        area.mkdir(parents=True, exist_ok=True)
        _folder(area)
        dest = area/spec['id']
        must(not os.path.lexists(dest), '同じIDの音源は上書きしません。')
        with tempfile.TemporaryDirectory(dir=area) as tmp:
            stage = Path(tmp)/'ready'
            stage.mkdir()
            total = 0
            peak = 0.
            for r in spec['samples']:
                p = root/r['file']
                _folder(root)
                audio = _read(p, MEDIA_LIMIT)
                total += len(audio)
                _limit(total, TOTAL_LIMIT, '単音の合計')
                peak = max(peak, float(np.max(np.abs(_pcm(audio, r)[0]))))
                soundlab.reject_reference(p, blocked)
                path = stage/p.name
                path.write_bytes(audio)
                soundlab.reject_reference(path, blocked)
            (stage/'pack.json').write_bytes(raw)
            # Generated here, never accepted from the granted input folder.
            (stage/'level.json').write_text(json.dumps({'gain': _gain(peak)}), encoding='ascii')
            stage.rename(dest)
        return 'live_pack_' + spec['id']


def scan():
    area = storage()
    result = {}
    if not area.is_dir():
        return result
    try:
        _folder(area)
        dirs = sorted(area.iterdir())
    except (OSError, ValueError):
        return result
    for folder in dirs:
        try:
            _plain(folder, True)
            spec = _index(_read(folder/'pack.json', INDEX_LIMIT))
            if spec['id'] != folder.name:
                continue
            total = 0
            peak = 0.
            for r in spec['samples']:
                p = folder/r['file']
                info = _plain(p)
                total += info.st_size
                must(total <= TOTAL_LIMIT and info.st_size <= MEDIA_LIMIT)
                peak = max(peak, _verify(p, info.st_mtime_ns, info.st_size, r['sha256']))
            level = folder/'level.json'
            # Older packs lack the sidecar. Derive exactly the same value without rewriting them.
            gain = _gain(peak)
            if os.path.lexists(level):
                stored = json.loads(_read(level, 256))
                must(type(stored) is dict and number(stored.get('gain'),0,64)
                     and abs(stored['gain']-gain) < 1e-6)
                gain = stored['gain']
            spec['gain'] = gain
            result['pack_'+folder.name] = spec
        except (OSError, ValueError, KeyError, TypeError, RuntimeError, RecursionError):
            continue
    return result


@functools.lru_cache(4096)
def _verify(path, stamp, size, digest):
    data, _ = _pcm(_read(path, MEDIA_LIMIT), dict(file=path.name, sha256=digest))
    return float(np.max(np.abs(data)))


@functools.lru_cache(12)
def _sample(path, digest):
    data, rate = _pcm(_read(path, MEDIA_LIMIT), dict(file=path.name, sha256=digest))
    if data.shape[1] == 1:
        data = np.repeat(data, 2, axis=1)
    return data, rate


def render(spec, event):
    # Select a layer by articulation, playing pitch and dynamic. Round-robin equivalent takes.
    v = event.velocity
    def cost(r):
        return (r['articulation'] != (event.style or 'base'), abs(r['pitch']-event.pitch), abs(r['velocity']-v*96))
    best = min(map(cost, spec['samples']))
    rows = [r for r in spec['samples'] if cost(r) == best]
    row = rows[event.take % len(rows)]
    src, sr = _sample(storage()/spec['id']/row['file'], row['sha256'])
    step = sr/F * 2**((event.pitch-row['root'])/12)
    size = min(event.frames, 20*F)
    hold = spec['kind'] in ('sustain','choir')
    frames = size if hold else max(2, min(int(len(src)/step), size+F//6))
    # Interpolate in blocks. Bound scratch memory even at extreme transpositions.
    out = np.empty((frames, 2), 'f')
    width = max(2, len(src)//12)
    end, cycle = 3*len(src)//4, len(src)//2
    for a in range(0, frames, 32768):
        view = out[a:a+32768]
        pos = (a+np.arange(len(view)))*step
        if hold:
            pos = np.where(pos < end, pos, (pos-end)%cycle+end-cycle)
        def interp(t):
            t = np.minimum(t, len(src)-1.001)
            j = t.astype(int)
            return src[j]+(src[j+1]-src[j])*(t-j)[:,None]
        view[:] = interp(pos)
        if hold:
            overlap = pos >= end-width
            theta = (pos[overlap]-end+width)[:,None]*(np.pi/2/width)
            view[overlap] = view[overlap]*np.cos(theta)+interp(pos[overlap]-cycle)*np.sin(theta)
    fade = min(frames//2, F//40)
    out[-fade:] *= np.linspace(1,0,fade)[:,None]
    fade = min(fade, 64)
    out[:fade] *= np.linspace(0,1,fade)[:,None]
    return out * (min(v*.4,.68)*spec['gain']), 0
