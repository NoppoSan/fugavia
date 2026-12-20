"""Optional CC0 samples. No network or installation on application startup."""
import hashlib
import io
import json
import math
from pathlib import Path
import re
import wave

ROOT = Path(__file__).resolve().parents[1]
COMMITS = {'VSCO-2-CE':'440300901dfe9275fd84e0b7763af1f8443ae62e',
           'VCSL':'c1ea7bcc3c7309650ab0da9d15c9cd1fbc4a4c7e'}

def manifest(root):
    path = root/'spec/palette.json'
    if not path.is_file():
        return []
    spec = json.loads(path.read_text('utf-8-sig'))
    if spec['commits'] != COMMITS or len(spec['samples']) > 300:
        raise ValueError('Unexpected sample source')
    for key, pitch, layer, repo, name, sha, size in spec['samples']:
        if not (re.fullmatch('[a-z]+', key) and math.isfinite(pitch) and 0 <= pitch <= 127
                and layer in ('base','pp','ff','rr') and repo in COMMITS and name.lower().endswith('.wav')
                and '..' not in name and re.fullmatch('[0-9a-f]{64}', sha) and 44 <= size <= 12000000):
            raise ValueError('Unexpected sample metadata')
    return spec['samples']

def available(bank, root=ROOT):
    # Prefer an existing user bank. An optional install never edits bank.json.
    extra = {}
    original = {key for key, rows in bank.items() if any(not row[1].startswith('palette/') for row in rows)}
    for key, pitch, layer, _, _, sha, size in manifest(root):
        name = 'palette/'+sha+'.wav'
        path = root/'instruments'/name
        if not path.is_file() or path.stat().st_size != size:
            continue
        if layer == 'base':
            if key not in original and not any(row[1] == name for row in bank.get(key, [])):
                bank.setdefault(key, []).append([pitch, name])
        elif key in bank and any(row[0] == pitch for row in bank[key]):
            extra[key, pitch, layer] = name
    return extra

def ready(bank, layers, root=ROOT):
    rows = manifest(root)
    return bool(rows) and all((any(n[0] == pitch for n in bank.get(key, [])) if layer == 'base'
                               else (key, pitch, layer) in layers)
                              for key, pitch, layer, *_ in rows)

def verify(data, sha, size):
    if len(data) != size or hashlib.sha256(data).hexdigest() != sha:
        raise ValueError('Sample checksum mismatch')
    with wave.open(io.BytesIO(data)) as w:
        if (w.getnchannels() not in (1, 2) or w.getframerate() not in (44100, 48000, 96000)
                or w.getnframes() > w.getframerate()*45 or w.getsampwidth() not in (2, 3, 4)):
            raise ValueError('Unsupported PCM data')

def plan(rows):
    if not rows:
        raise ValueError('音源一覧が見つかりません。')
    sources = sorted({row[3] for row in rows})
    versions = {repo: COMMITS[repo] for repo in sources}
    raw = json.dumps([versions, rows], separators=(',', ':')).encode()
    return dict(count=len(rows), bytes=sum(r[-1] for r in rows), sources=' / '.join(sources),
                versions=versions, license='CC0 1.0', digest=hashlib.sha256(raw).hexdigest())


def install(job, root=ROOT, expected=None):
    return download(job, root/'instruments/palette', manifest(root), expected, verify)


def download(job, directory, rows, expected, check_audio):
    # Bind this run to the exact list and revisions shown by the native dialog.
    actual = plan(rows)
    if expected is not None and actual['digest'] != expected:
        raise ValueError('取得対象が変わりました。一覧を再確認してください。')
    job.check()
    import tempfile
    import urllib.parse
    import urllib.request
    class NoRedirect(urllib.request.HTTPRedirectHandler):
        def redirect_request(self, *args, **kwargs):
            raise ValueError('Unexpected redirect')
    client = urllib.request.build_opener(NoRedirect)
    if directory.resolve() != directory:
        raise ValueError('Unexpected palette directory')
    directory.mkdir(parents=True, exist_ok=True)
    for i, (_, _, _, repo, name, sha, size) in enumerate(rows, 1):
        job.phase(f'{i}/{len(rows)}　録音を準備中　完了{i-1}・残り{len(rows)-i+1}')
        path = directory/(sha+'.wav')
        if path.resolve() != path:
            raise ValueError('Unexpected sample path')
        if path.exists():
            check_audio(path.read_bytes(), sha, size)
            continue
        url = ('https://raw.githubusercontent.com/sgossner/'+repo+'/'+COMMITS[repo]+'/'
               +urllib.parse.quote(name))
        with client.open(url, timeout=25) as r:
            data = bytearray()
            while len(data) <= size:
                job.check()
                piece = r.read(min(65536, size+1-len(data)))
                if not piece:
                    break
                data.extend(piece)
        job.check()
        check_audio(data, sha, size)
        with tempfile.TemporaryDirectory(dir=directory) as folder:
            tmp = Path(folder)/'sound.wav'
            tmp.write_bytes(data)
            tmp.rename(path)
    return len(rows)
